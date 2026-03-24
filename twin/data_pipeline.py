"""LLM Twin 데이터 수집 파이프라인. 시장 데이터 + 뉴스 + 판단 추적 + 결과 추적."""

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf
import yaml

from twin.feature_store import FeatureStore, Experience

os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

log = logging.getLogger(__name__)

WATCHLIST_PATH = Path(__file__).parent.parent / "config" / "watchlist.yaml"


# ============================================================
# 1. 시장 데이터 수집기
# ============================================================

class MarketDataCollector:
    """매일 전 종목의 OHLCV + 지표를 Feature Store에 저장."""

    def __init__(self):
        self.store = FeatureStore()

    def collect_all(self) -> dict:
        """watchlist 전체 종목 데이터 수집 + 지표 계산 + 저장."""
        from data.collector import DataCollector
        from data.indicators import TechnicalEngine
        from data.fundamentals import FundamentalCalculator
        from core.models import MarketType

        collector = DataCollector()
        engine = TechnicalEngine()
        fund_calc = FundamentalCalculator(collector)

        with open(WATCHLIST_PATH, encoding="utf-8") as f:
            watchlist = yaml.safe_load(f)

        results = {"success": 0, "failed": 0, "tickers": []}

        all_stocks = [
            (s["ticker"], MarketType.US) for s in watchlist.get("us_stocks", [])
        ] + [
            (s["ticker"], MarketType.KR) for s in watchlist.get("kr_stocks", [])
        ]

        for ticker, market in all_stocks:
            try:
                df = collector.get_price_history(ticker, market, days=200)
                indicators = engine.calculate(ticker, market, df)

                # 펀더멘털 (실패해도 무시)
                fund = {}
                try:
                    f_packet = fund_calc.calculate(ticker, market)
                    fund = {"per": f_packet.per, "roe": f_packet.roe}
                except Exception:
                    pass

                # Feature Store에 스냅샷 저장 (결정 없이 데이터만)
                snapshot = {
                    "ticker": ticker,
                    "current_price": indicators.current_price,
                    "rsi_14": indicators.rsi_14,
                    "macd_value": indicators.macd_value,
                    "macd_histogram": indicators.macd_histogram,
                    "bb_pct_b": indicators.bb_pct_b,
                    "atr_20": indicators.atr_20,
                    "trend_short": indicators.trend_short,
                    "trend_medium": indicators.trend_medium,
                    "golden_cross": indicators.golden_cross,
                    "death_cross": indicators.death_cross,
                    "volume": indicators.volume,
                    "avg_volume_20d": indicators.avg_volume_20d,
                    "ma_5": indicators.ma_5,
                    "ma_20": indicators.ma_20,
                    "ma_60": indicators.ma_60,
                    **fund,
                }

                # daily_snapshots 테이블에 저장
                self._save_daily_snapshot(ticker, market.value, snapshot)

                results["success"] += 1
                results["tickers"].append(ticker)
                log.info(f"[DataPipeline] {ticker} 수집 완료")

            except Exception as e:
                results["failed"] += 1
                log.warning(f"[DataPipeline] {ticker} 실패: {e}")

        log.info(f"[DataPipeline] 수집 완료: {results['success']}/{results['success']+results['failed']}")
        return results

    def _save_daily_snapshot(self, ticker: str, market: str, data: dict):
        """일일 스냅샷을 twin DB에 저장."""
        from sqlalchemy import Column, DateTime, Float, Integer, String, Text, create_engine
        from twin.feature_store import Base, DB_PATH
        from sqlalchemy.orm import sessionmaker

        engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
        Session = sessionmaker(bind=engine)
        session = Session()

        # daily_indicators 테이블이 없으면 생성
        from sqlalchemy import inspect
        inspector = inspect(engine)
        if "daily_indicators" not in inspector.get_table_names():
            from sqlalchemy import Table, MetaData
            meta = MetaData()
            Table(
                "daily_indicators", meta,
                Column("id", Integer, primary_key=True, autoincrement=True),
                Column("date", String),
                Column("ticker", String),
                Column("market", String),
                Column("data", Text),
                Column("created_at", DateTime, default=datetime.now),
            )
            meta.create_all(engine)

        # 저장
        from sqlalchemy import text
        today = datetime.now().strftime("%Y-%m-%d")
        session.execute(
            text("INSERT OR REPLACE INTO daily_indicators (date, ticker, market, data, created_at) VALUES (:d, :t, :m, :data, :ts)"),
            {"d": today, "t": ticker, "m": market,
             "data": json.dumps(data, ensure_ascii=False, default=str),
             "ts": datetime.now()},
        )
        session.commit()
        session.close()


# ============================================================
# 2. 뉴스/감성 수집기
# ============================================================

class NewsCollector:
    """뉴스 헤드라인 수집 + 감성 분석 (Ollama로 요약)."""

    OLLAMA_URL = "http://localhost:11434"

    def collect_news(self, ticker: str) -> list[dict]:
        """yfinance에서 뉴스 헤드라인을 가져온다."""
        try:
            t = yf.Ticker(ticker)
            news = t.news or []
            results = []
            for item in news[:10]:
                # yfinance 1.x: content.title 구조
                content = item.get("content", item)
                title = content.get("title", "") or item.get("title", "")
                summary = content.get("summary", "")
                pub_date = content.get("pubDate", "") or item.get("providerPublishTime", "")
                results.append({
                    "title": title,
                    "summary": summary,
                    "published": pub_date,
                })
            return results
        except Exception as e:
            log.warning(f"[News] {ticker} 뉴스 수집 실패: {e}")
            return []

    def analyze_sentiment(self, headlines: list[str]) -> dict:
        """뉴스 헤드라인의 감성을 분석한다 (Ollama)."""
        if not headlines:
            return {"sentiment": 0.0, "summary": "뉴스 없음"}

        joined = "\n".join(f"- {h}" for h in headlines[:10])
        prompt = f"""다음 뉴스 헤드라인의 투자 감성을 분석하세요.

{joined}

반드시 JSON으로만 답하세요:
{{"sentiment": -1.0~1.0, "summary": "한줄 요약", "bullish_count": 0, "bearish_count": 0}}"""

        try:
            resp = requests.post(
                f"{self.OLLAMA_URL}/api/chat",
                json={
                    "model": "gemma3:12b",
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 300},
                },
                timeout=180,
            )
            text = resp.json().get("message", {}).get("content", "")
            start = text.find("{")
            end = text.rfind("}") + 1
            if start != -1 and end > start:
                return json.loads(text[start:end])
        except Exception as e:
            log.warning(f"[News] 감성 분석 실패: {e}")

        return {"sentiment": 0.0, "summary": "분석 실패"}

    def collect_and_analyze(self, ticker: str) -> dict:
        """뉴스 수집 + 감성 분석 통합."""
        news = self.collect_news(ticker)
        if not news:
            return {"ticker": ticker, "news_count": 0, "sentiment": 0.0, "summary": "뉴스 없음"}

        headlines = [n["title"] for n in news if n["title"]]
        sentiment = self.analyze_sentiment(headlines)

        return {
            "ticker": ticker,
            "news_count": len(news),
            "headlines": headlines[:5],
            **sentiment,
        }


# ============================================================
# 3. 결과 추적기
# ============================================================

class OutcomeTracker:
    """과거 판단의 결과를 추적하고 라벨을 업데이트한다."""

    def __init__(self):
        self.store = FeatureStore()

    def update_all_pending(self) -> dict:
        """5일 이상 지난 미확인 경험의 결과를 업데이트."""
        from data.collector import DataCollector
        from core.models import MarketType

        session = self.store.Session()
        cutoff = datetime.now() - timedelta(days=5)
        pending = (
            session.query(Experience)
            .filter(Experience.was_correct.is_(None))
            .filter(Experience.timestamp < cutoff)
            .all()
        )
        session.close()

        if not pending:
            return {"updated": 0, "pending": 0}

        collector = DataCollector()
        updated = 0
        errors = 0

        for exp in pending:
            try:
                mkt = MarketType.KR if exp.market == "KR" else MarketType.US
                df = collector.get_price_history(exp.ticker, mkt, days=30)
                close = df["Close"].squeeze() if isinstance(df["Close"], pd.DataFrame) else df["Close"]
                current = float(close.iloc[-1])
                self.store.update_outcome(exp.id, price_after_5d=current)
                updated += 1
            except Exception as e:
                errors += 1
                log.warning(f"[Outcome] {exp.ticker} #{exp.id} 실패: {e}")

        log.info(f"[Outcome] 업데이트: {updated}건, 실패: {errors}건")
        return {"updated": updated, "errors": errors, "total_pending": len(pending)}


# ============================================================
# 4. 시장 레짐 감지기
# ============================================================

class RegimeDetector:
    """현재 시장 레짐(상태)을 분류한다."""

    def detect(self) -> dict:
        """VIX, SPY 추세, 변동성으로 시장 레짐 분류."""
        try:
            vix_df = yf.download("^VIX", period="1mo", progress=False, auto_adjust=True)
            spy_df = yf.download("SPY", period="3mo", progress=False, auto_adjust=True)

            vix_close = vix_df["Close"].squeeze()
            spy_close = spy_df["Close"].squeeze()

            vix_now = float(vix_close.iloc[-1])
            vix_avg = float(vix_close.mean())

            # SPY 추세
            spy_ma20 = float(spy_close.tail(20).mean())
            spy_ma60 = float(spy_close.tail(60).mean())
            spy_now = float(spy_close.iloc[-1])
            spy_return_1m = (spy_now - float(spy_close.iloc[-22])) / float(spy_close.iloc[-22]) * 100

            # 레짐 분류
            if vix_now > 30:
                regime = "CRISIS"
                description = "공포 상태. 변동성 극대화. 방어적 포지션 권장."
            elif vix_now > 20:
                regime = "HIGH_VOL"
                description = "높은 변동성. 포지션 축소 및 신중한 접근 필요."
            elif spy_now > spy_ma20 > spy_ma60:
                regime = "BULL"
                description = "상승 추세. 적극적 매수 가능."
            elif spy_now < spy_ma20 < spy_ma60:
                regime = "BEAR"
                description = "하락 추세. 매수 자제, 현금 비중 확대."
            else:
                regime = "NEUTRAL"
                description = "횡보 구간. 선별적 매매."

            return {
                "regime": regime,
                "description": description,
                "VIX": round(vix_now, 1),
                "VIX_avg_1m": round(vix_avg, 1),
                "SPY_return_1m": round(spy_return_1m, 1),
                "SPY_trend": "up" if spy_now > spy_ma20 > spy_ma60 else ("down" if spy_now < spy_ma20 else "sideways"),
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            log.error(f"[Regime] 감지 실패: {e}")
            return {"regime": "UNKNOWN", "error": str(e)}


# ============================================================
# 5. 통합 파이프라인
# ============================================================

class TwinDataPipeline:
    """LLM Twin 데이터 수집 통합 파이프라인."""

    def __init__(self):
        self.market_collector = MarketDataCollector()
        self.news_collector = NewsCollector()
        self.outcome_tracker = OutcomeTracker()
        self.regime_detector = RegimeDetector()

    def run_daily(self) -> dict:
        """매일 실행하는 전체 데이터 수집."""
        results = {}

        # 1. 시장 레짐 감지
        log.info("[Pipeline] 1/4 시장 레짐 감지...")
        results["regime"] = self.regime_detector.detect()

        # 2. 시장 데이터 수집
        log.info("[Pipeline] 2/4 시장 데이터 수집...")
        results["market_data"] = self.market_collector.collect_all()

        # 3. 뉴스 수집 (주요 종목만)
        log.info("[Pipeline] 3/4 뉴스 수집...")
        news_results = {}
        for ticker in ["AAPL", "MSFT", "NVDA"]:  # 주요 3종목만
            try:
                news_results[ticker] = self.news_collector.collect_and_analyze(ticker)
            except Exception as e:
                news_results[ticker] = {"error": str(e)}
        results["news"] = news_results

        # 4. 결과 추적
        log.info("[Pipeline] 4/4 결과 추적...")
        results["outcomes"] = self.outcome_tracker.update_all_pending()

        log.info("[Pipeline] 데이터 수집 파이프라인 완료")
        return results

    def run_quick(self, ticker: str) -> dict:
        """단일 종목 빠른 수집 (에이전트용)."""
        result = {}

        # 레짐
        result["regime"] = self.regime_detector.detect()

        # 뉴스
        result["news"] = self.news_collector.collect_and_analyze(ticker)

        return result

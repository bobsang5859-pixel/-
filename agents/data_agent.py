"""데이터 에이전트. 시세/뉴스/재무 수집 + 지표 계산을 자율 수행."""

import os
import logging

os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

from agents.base import BaseAgent, Tool
from core.models import MarketType

log = logging.getLogger(__name__)


# ===== 도구 함수 정의 =====

def tool_get_price(ticker: str, market: str = "US") -> dict:
    """종목 시세 데이터를 가져온다."""
    from data.collector import DataCollector
    collector = DataCollector()
    mkt = MarketType.KR if market == "KR" else MarketType.US
    df = collector.get_price_history(ticker, mkt, days=200)
    latest = df.iloc[-1]
    prev = df.iloc[-2]
    change = (float(latest["Close"]) - float(prev["Close"])) / float(prev["Close"]) * 100
    return {
        "ticker": ticker,
        "current_price": round(float(latest["Close"]), 2),
        "prev_close": round(float(prev["Close"]), 2),
        "change_pct": round(change, 2),
        "volume": int(latest["Volume"]),
        "data_days": len(df),
    }


def tool_get_indicators(ticker: str, market: str = "US") -> dict:
    """기술 지표를 계산한다."""
    from data.collector import DataCollector
    from data.indicators import TechnicalEngine
    collector = DataCollector()
    engine = TechnicalEngine()
    mkt = MarketType.KR if market == "KR" else MarketType.US
    df = collector.get_price_history(ticker, mkt, days=200)
    packet = engine.calculate(ticker, mkt, df)
    return {
        "ticker": ticker,
        "rsi_14": packet.rsi_14,
        "macd": round(packet.macd_value, 4),
        "macd_signal": round(packet.macd_signal, 4),
        "macd_histogram": round(packet.macd_histogram, 4),
        "bb_pct_b": packet.bb_pct_b,
        "atr_20": round(packet.atr_20, 2),
        "ma_5": round(packet.ma_5, 2),
        "ma_20": round(packet.ma_20, 2),
        "ma_60": round(packet.ma_60, 2),
        "trend_short": packet.trend_short,
        "trend_medium": packet.trend_medium,
        "golden_cross": packet.golden_cross,
        "death_cross": packet.death_cross,
    }


def tool_get_fundamentals(ticker: str, market: str = "US") -> dict:
    """펀더멘털 데이터를 가져온다."""
    from data.collector import DataCollector
    from data.fundamentals import FundamentalCalculator
    collector = DataCollector()
    calc = FundamentalCalculator(collector)
    mkt = MarketType.KR if market == "KR" else MarketType.US
    packet = calc.calculate(ticker, mkt)
    return {
        "ticker": ticker,
        "per": packet.per,
        "pbr": packet.pbr,
        "roe": round(packet.roe * 100, 1) if packet.roe else None,
        "debt_ratio": packet.debt_ratio,
        "dividend_yield": round(packet.dividend_yield * 100, 2) if packet.dividend_yield else None,
        "market_cap": packet.market_cap,
    }


def tool_collect_all_data() -> dict:
    """전 종목 데이터를 일괄 수집하여 Feature Store에 저장한다."""
    from twin.data_pipeline import MarketDataCollector
    return MarketDataCollector().collect_all()


def tool_detect_regime() -> dict:
    """현재 시장 레짐(상태)을 감지한다."""
    from twin.data_pipeline import RegimeDetector
    return RegimeDetector().detect()


def tool_get_news(ticker: str) -> dict:
    """종목의 최근 뉴스를 수집한다."""
    from twin.data_pipeline import NewsCollector
    return NewsCollector().collect_and_analyze(ticker)


def tool_get_watchlist() -> list:
    """관심 종목 목록을 반환한다."""
    import yaml
    from pathlib import Path
    path = Path(__file__).parent.parent / "config" / "watchlist.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    result = []
    for s in data.get("us_stocks", []):
        result.append({"ticker": s["ticker"], "name": s["name"], "market": "US"})
    for s in data.get("kr_stocks", []):
        result.append({"ticker": s["ticker"], "name": s["name"], "market": "KR"})
    return result


# ===== 에이전트 정의 =====

TOOLS = [
    Tool(
        name="get_price",
        description="종목의 현재 시세(가격, 등락률, 거래량)를 조회한다",
        parameters={"ticker": "종목코드", "market": "US 또는 KR"},
        function=tool_get_price,
    ),
    Tool(
        name="get_indicators",
        description="종목의 기술 지표(RSI, MACD, 볼린저밴드, 이동평균선, 추세)를 계산한다",
        parameters={"ticker": "종목코드", "market": "US 또는 KR"},
        function=tool_get_indicators,
    ),
    Tool(
        name="get_fundamentals",
        description="종목의 펀더멘털(PER, PBR, ROE, 배당률, 시가총액)을 조회한다",
        parameters={"ticker": "종목코드", "market": "US 또는 KR"},
        function=tool_get_fundamentals,
    ),
    Tool(
        name="get_watchlist",
        description="관심 종목 목록을 조회한다",
        parameters={},
        function=tool_get_watchlist,
    ),
    Tool(
        name="collect_all_data",
        description="전 종목 데이터를 일괄 수집하여 Feature Store에 저장한다",
        parameters={},
        function=tool_collect_all_data,
    ),
    Tool(
        name="detect_regime",
        description="현재 시장 레짐(BULL/BEAR/CRISIS/NEUTRAL)을 감지한다",
        parameters={},
        function=tool_detect_regime,
    ),
    Tool(
        name="get_news",
        description="종목의 최근 뉴스 헤드라인과 감성을 분석한다",
        parameters={"ticker": "종목코드"},
        function=tool_get_news,
    ),
]


def create_data_agent() -> BaseAgent:
    return BaseAgent(
        name="데이터 에이전트",
        role="투자 데이터 전문가. 시세, 기술 지표, 펀더멘털 데이터를 수집하고 정리합니다. 도구를 사용하여 실시간 데이터를 가져옵니다.",
        tools=TOOLS,
        max_iterations=5,
    )

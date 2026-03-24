"""메인 스케줄러. 전체 파이프라인을 오케스트레이션한다."""

import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv

from ai.claude_client import ClaudeClient
from ai.market_interpreter import MarketInterpreter
from core.models import AIProposal, MarketType
from data.collector import DataCollector
from data.indicators import TechnicalEngine
from data.fundamentals import FundamentalCalculator
from execution.broker_mock import MockBroker
from execution.order_executor import OrderExecutor
from execution.position_manager import PositionManager
from notifications.telegram_bot import TelegramNotifier
from risk.gate import RiskGate, RiskLimits
from risk.kill_switch import KillSwitch
from risk.position_sizer import PositionSizer
from storage.database import Database
from storage.queries import add_audit_log, save_ai_proposal, save_risk_check

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(
            Path(__file__).parent / "logs" / "trading.log",
            encoding="utf-8",
        ),
    ],
)
log = logging.getLogger(__name__)


class TradingSystem:
    """AI 투자 시스템 메인 클래스."""

    def __init__(self):
        load_dotenv()

        # 설정 로드
        config_path = Path(__file__).parent / "config" / "trading_rules.yaml"
        with open(config_path, encoding="utf-8") as f:
            self.config = yaml.safe_load(f)

        # 컴포넌트 초기화
        self.db = Database()
        self.db.create_tables()

        self.collector = DataCollector(
            fmp_api_key=os.getenv("FMP_API_KEY", ""),
            dart_api_key=os.getenv("DART_API_KEY", ""),
        )
        self.tech_engine = TechnicalEngine()
        self.fundamental_calc = FundamentalCalculator(self.collector)

        self.claude_client = ClaudeClient()
        self.interpreter = MarketInterpreter(self.claude_client)

        risk_config = self.config.get("risk_limits", {})
        self.risk_limits = RiskLimits(**risk_config)
        self.risk_gate = RiskGate(self.risk_limits)
        self.position_sizer = PositionSizer(self.risk_limits)

        self.kill_switch = KillSwitch(
            daily_loss_trigger_pct=self.config.get("kill_switch", {}).get(
                "daily_loss_trigger_pct", 0.05
            )
        )

        # 브로커 선택: KIS 키가 있으면 실전, 없으면 모의
        kis_key = os.getenv("KIS_APP_KEY", "")
        if kis_key:
            from execution.broker_kis import KISBroker
            self.broker = KISBroker()
            log.info("브로커: 한국투자증권 (실전)" if not self.broker.mock else "브로커: 한국투자증권 (모의투자)")
        else:
            self.broker = MockBroker(initial_cash=5_000_000)
            log.info("브로커: Mock (시뮬레이션)")

        self.executor = OrderExecutor(self.broker)
        self.position_mgr = PositionManager()
        self.notifier = TelegramNotifier()

    def run_analysis(self, market: MarketType = MarketType.US) -> list[dict]:
        """
        전체 분석 파이프라인 실행.

        Returns:
            리스크 게이트를 통과한 제안 목록
        """
        # Kill Switch 확인
        self.kill_switch.ensure_safe()

        # 관심 종목 로드
        watchlist_path = Path(__file__).parent / "config" / "watchlist.yaml"
        with open(watchlist_path, encoding="utf-8") as f:
            watchlist = yaml.safe_load(f)

        key = "us_stocks" if market == MarketType.US else "kr_stocks"
        stocks = watchlist.get(key, [])

        approved_proposals = []
        session = self.db.get_session()

        for stock in stocks:
            ticker = stock["ticker"]
            log.info(f"=== 분석 시작: {ticker} ({stock.get('name', '')}) ===")

            try:
                # STEP 1-2: 데이터 수집 + 기술 지표 계산
                df = self.collector.get_price_history(ticker, market)
                indicators = self.tech_engine.calculate(ticker, market, df)

                # STEP 3: 펀더멘털 (선택)
                fundamentals = None
                try:
                    fundamentals = self.fundamental_calc.calculate(ticker, market)
                except Exception as e:
                    log.warning(f"펀더멘털 데이터 수집 실패 ({ticker}): {e}")

                # STEP 4: 포트폴리오 상태
                balance = self.broker.get_balance()
                portfolio = self.position_mgr.get_portfolio_dict(balance["cash"])

                # STEP 5: AI 판단 요청
                result = self.interpreter.interpret(
                    indicators=indicators,
                    fundamentals=fundamentals,
                    portfolio_context=json.dumps(
                        {"현금비중": f"{balance['cash'] / balance['total_value']:.1%}",
                         "포지션수": len(portfolio["positions"])},
                        ensure_ascii=False,
                    ),
                )

                if isinstance(result, dict) and "error" in result:
                    log.error(f"AI 판단 실패 ({ticker}): {result}")
                    continue

                proposal: AIProposal = result
                save_ai_proposal(session, proposal)
                add_audit_log(session, "PROPOSAL_CREATED", {
                    "ticker": ticker,
                    "direction": proposal.direction.value,
                    "confidence": proposal.confidence,
                })

                # STEP 6: 리스크 게이트
                if proposal.direction.value == "HOLD":
                    log.info(f"{ticker}: AI 판단 = HOLD. 건너뜀.")
                    continue

                risk_result = self.risk_gate.check(
                    proposal=proposal,
                    current_price=indicators.current_price,
                    portfolio=portfolio,
                    today_loss=0.0,
                )
                save_risk_check(session, risk_result)

                if risk_result.status == "PASSED":
                    add_audit_log(session, "RISK_PASSED", {"ticker": ticker})
                    approved_proposals.append({
                        "proposal": proposal,
                        "risk_check": risk_result,
                        "current_price": indicators.current_price,
                        "stock_info": stock,
                    })
                else:
                    add_audit_log(session, "RISK_REJECTED", {
                        "ticker": ticker,
                        "failures": risk_result.failures,
                    })

            except Exception as e:
                log.error(f"분석 실패 ({ticker}): {e}", exc_info=True)
                continue

        session.close()

        # STEP 7: 알림
        if approved_proposals:
            self.notifier.send_proposal_alert(len(approved_proposals))
            log.info(f"승인 대기 제안: {len(approved_proposals)}건")

        return approved_proposals


def run_once():
    """수동 1회 실행."""
    system = TradingSystem()

    print("=== AI 투자 시스템 시작 ===")
    print(f"시간: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    for market in [MarketType.US, MarketType.KR]:
        proposals = system.run_analysis(market)
        print(f"\n=== {market.value} 결과: {len(proposals)}건 승인 대기 ===")
        for p in proposals:
            prop = p["proposal"]
            print(
                f"  {prop.ticker}: {prop.direction.value} "
                f"(신뢰도 {prop.confidence:.2f}, "
                f"목표 {prop.target_return_pct:.1%}, "
                f"손절 {prop.stop_loss_pct:.1%})"
            )
            print(f"    근거: {prop.reasoning[:100]}...")


def run_scheduled():
    """APScheduler로 자동 스케줄 실행."""
    from apscheduler.schedulers.blocking import BlockingScheduler

    system = TradingSystem()
    scheduler = BlockingScheduler()

    def kr_analysis():
        log.info("=== 한국 시장 정기 분석 시작 ===")
        try:
            system.run_analysis(MarketType.KR)
        except Exception as e:
            log.error(f"KR 분석 실패: {e}", exc_info=True)
            system.notifier.send_error(f"KR 분석 실패: {e}")

    def us_analysis():
        log.info("=== 미국 시장 정기 분석 시작 ===")
        try:
            system.run_analysis(MarketType.US)
        except Exception as e:
            log.error(f"US 분석 실패: {e}", exc_info=True)
            system.notifier.send_error(f"US 분석 실패: {e}")

    def daily_snapshot():
        log.info("=== 일일 스냅샷 생성 ===")
        try:
            balance = system.broker.get_balance()
            session = system.db.get_session()
            from storage.models_db import DailySnapshot
            snap = DailySnapshot(
                date=datetime.now().strftime("%Y-%m-%d"),
                total_value=balance["total_value"],
                cash=balance["cash"],
                invested=balance["total_value"] - balance["cash"],
                num_positions=len(balance["positions"]),
            )
            session.add(snap)
            session.commit()
            session.close()
            log.info(f"스냅샷 저장: 총자산 {balance['total_value']:,.0f}")
        except Exception as e:
            log.error(f"스냅샷 실패: {e}", exc_info=True)

    def twin_data_pipeline():
        log.info("=== Twin 데이터 수집 파이프라인 ===")
        try:
            from twin.data_pipeline import TwinDataPipeline
            pipe = TwinDataPipeline()
            pipe.run_daily()
        except Exception as e:
            log.error(f"Twin 데이터 파이프라인 실패: {e}", exc_info=True)

    def weekly_train():
        log.info("=== 주간 ML 학습 ===")
        try:
            from twin.auto_train import run_full_pipeline
            run_full_pipeline()
        except Exception as e:
            log.error(f"주간 학습 실패: {e}", exc_info=True)

    # 스케줄 등록 (KST 기준)
    scheduler.add_job(kr_analysis, "cron", hour=8, minute=30, timezone="Asia/Seoul",
                      id="kr_analysis", name="KR 시장 분석")
    scheduler.add_job(us_analysis, "cron", hour=21, minute=0, timezone="Asia/Seoul",
                      id="us_analysis", name="US 시장 분석")
    scheduler.add_job(daily_snapshot, "cron", hour=22, minute=0, timezone="Asia/Seoul",
                      id="daily_snapshot", name="일일 스냅샷")
    scheduler.add_job(twin_data_pipeline, "cron", hour=7, minute=0, timezone="Asia/Seoul",
                      id="twin_data", name="Twin 데이터 수집")
    scheduler.add_job(weekly_train, "cron", day_of_week="sun", hour=23, minute=0,
                      timezone="Asia/Seoul", id="weekly_train", name="주간 ML 학습")

    print("=== AI 투자 시스템 스케줄러 시작 ===")
    print("  Twin 수집: 매일 07:00 KST")
    print("  KR 분석:   매일 08:30 KST")
    print("  US 분석:   매일 21:00 KST")
    print("  스냅샷:    매일 22:00 KST")
    print("  ML 학습:   매주 일요일 23:00 KST")
    print("  종료: Ctrl+C")
    print()

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\n스케줄러 종료.")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="AI 투자 시스템")
    parser.add_argument("--schedule", action="store_true", help="스케줄 모드로 실행")
    parser.add_argument("--market", choices=["US", "KR", "ALL"], default="ALL", help="분석할 시장")
    args = parser.parse_args()

    if args.schedule:
        run_scheduled()
    else:
        run_once()


if __name__ == "__main__":
    main()

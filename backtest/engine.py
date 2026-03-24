"""백테스팅 엔진. 과거 데이터로 전략을 시뮬레이션한다."""

import logging
from datetime import datetime

import pandas as pd

from ai.claude_client import ClaudeClient
from ai.market_interpreter import MarketInterpreter
from backtest.metrics import calculate_metrics
from core.models import AIProposal, Direction, MarketType, TradeOrder
from data.indicators import TechnicalEngine
from execution.broker_mock import MockBroker
from execution.order_executor import OrderExecutor
from execution.position_manager import PositionManager
from risk.gate import RiskGate, RiskLimits
from risk.position_sizer import PositionSizer

log = logging.getLogger(__name__)


class BacktestEngine:
    """
    과거 데이터 기반 백테스팅.
    - 일별로 시뮬레이션 (윈도우 슬라이딩)
    - mock AI 사용 (Claude API 비용 절약)
    - 리스크 게이트, 포지션 사이저 모두 적용
    """

    def __init__(
        self,
        initial_cash: float = 10_000_000,
        risk_limits: RiskLimits | None = None,
    ):
        self.initial_cash = initial_cash
        self.risk_limits = risk_limits or RiskLimits()

    def run(
        self,
        ticker: str,
        market: MarketType,
        df: pd.DataFrame,
        window: int = 120,
        step: int = 5,
    ) -> dict:
        """
        단일 종목 백테스트.

        Args:
            ticker: 종목 코드
            market: 시장 구분
            df: 전체 OHLCV DataFrame
            window: 분석 윈도우 크기 (일)
            step: 분석 간격 (일) — 매일=1, 주간=5

        Returns:
            백테스트 결과 딕셔너리
        """
        tech_engine = TechnicalEngine()
        claude_client = ClaudeClient(mock=True)
        interpreter = MarketInterpreter(claude_client)
        gate = RiskGate(self.risk_limits)
        sizer = PositionSizer(self.risk_limits)
        broker = MockBroker(initial_cash=self.initial_cash)
        executor = OrderExecutor(broker)
        pos_mgr = PositionManager()

        # 컬럼 정리 (yfinance MultiIndex)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
            df = df.loc[:, ~df.columns.duplicated()]

        close_col = df["Close"].squeeze() if isinstance(df["Close"], pd.DataFrame) else df["Close"]

        trades_log = []
        daily_values = []
        proposals_log = []

        total_days = len(df)
        analysis_dates = list(range(window, total_days, step))

        log.info(f"백테스트 시작: {ticker} | {total_days}일 | {len(analysis_dates)}회 분석")

        for i in analysis_dates:
            date = df.index[i]
            window_df = df.iloc[i - window: i + 1]
            current_price = float(close_col.iloc[i])

            # 가격 업데이트
            broker.set_price(ticker, current_price)
            pos_mgr.update_prices({ticker: current_price})

            # 손절/익절 체크
            triggers = pos_mgr.check_stop_loss_take_profit()
            for trigger in triggers:
                if trigger["ticker"] == ticker:
                    sell_order = TradeOrder(
                        ticker=ticker, market=market, direction=Direction.SELL,
                        quantity=pos_mgr.positions[ticker].quantity,
                        stop_loss_price=0, take_profit_price=0,
                        ai_proposal_id="auto", risk_check_id="auto",
                    )
                    sell_result = executor.execute(sell_order)
                    if sell_result.status.value == "FILLED":
                        pos_mgr.update_from_trade(
                            ticker, market, sell_result, Direction.SELL, 0, 0,
                        )
                        trades_log.append({
                            "date": str(date.date()) if hasattr(date, 'date') else str(date),
                            "direction": "SELL",
                            "reason": trigger["reason"],
                            "price": sell_result.filled_price,
                            "quantity": sell_result.filled_quantity,
                        })
                    # OrderExecutor의 멱등성 키 리셋
                    executor = OrderExecutor(broker)

            # 기술 지표 계산
            try:
                indicators = tech_engine.calculate(ticker, market, window_df)
            except Exception:
                continue

            # AI 판단 (mock)
            result = interpreter.interpret(indicators=indicators)
            if isinstance(result, dict) and "error" in result:
                continue

            proposal: AIProposal = result
            proposals_log.append({
                "date": str(date.date()) if hasattr(date, 'date') else str(date),
                "direction": proposal.direction.value,
                "confidence": proposal.confidence,
            })

            if proposal.direction.value == "HOLD":
                pass
            elif proposal.direction.value == "BUY" and ticker not in pos_mgr.positions:
                # 매수 시도
                portfolio = pos_mgr.get_portfolio_dict(broker.cash)
                risk_result = gate.check(proposal, current_price, portfolio)

                if risk_result.status == "PASSED":
                    qty = sizer.calculate_quantity(
                        proposal, risk_result, current_price,
                        portfolio["total_value"], portfolio["cash"],
                    )
                    if qty > 0:
                        order = TradeOrder(
                            ticker=ticker, market=market, direction=Direction.BUY,
                            quantity=qty,
                            stop_loss_price=current_price * (1 - proposal.stop_loss_pct),
                            take_profit_price=current_price * (1 + proposal.target_return_pct),
                            ai_proposal_id=proposal.id,
                            risk_check_id=risk_result.id,
                        )
                        trade_result = executor.execute(order)
                        if trade_result.status.value == "FILLED":
                            pos_mgr.update_from_trade(
                                ticker, market, trade_result, Direction.BUY,
                                stop_loss_price=order.stop_loss_price,
                                take_profit_price=order.take_profit_price,
                            )
                            trades_log.append({
                                "date": str(date.date()) if hasattr(date, 'date') else str(date),
                                "direction": "BUY",
                                "reason": "ai_signal",
                                "price": trade_result.filled_price,
                                "quantity": trade_result.filled_quantity,
                            })
                        executor = OrderExecutor(broker)

            elif proposal.direction.value == "SELL" and ticker in pos_mgr.positions:
                # 매도 시도
                qty = pos_mgr.positions[ticker].quantity
                order = TradeOrder(
                    ticker=ticker, market=market, direction=Direction.SELL,
                    quantity=qty,
                    stop_loss_price=0, take_profit_price=0,
                    ai_proposal_id=proposal.id,
                    risk_check_id="backtest",
                )
                trade_result = executor.execute(order)
                if trade_result.status.value == "FILLED":
                    pos_mgr.update_from_trade(
                        ticker, market, trade_result, Direction.SELL, 0, 0,
                    )
                    trades_log.append({
                        "date": str(date.date()) if hasattr(date, 'date') else str(date),
                        "direction": "SELL",
                        "reason": "ai_signal",
                        "price": trade_result.filled_price,
                        "quantity": trade_result.filled_quantity,
                    })
                executor = OrderExecutor(broker)

            # 일일 포트폴리오 가치 기록
            balance = broker.get_balance()
            daily_values.append({
                "date": str(date.date()) if hasattr(date, 'date') else str(date),
                "total_value": balance["total_value"],
                "cash": balance["cash"],
                "price": current_price,
            })

        # 최종 결산: 미청산 포지션 강제 매도
        if ticker in pos_mgr.positions:
            final_price = float(close_col.iloc[-1])
            broker.set_price(ticker, final_price)
            qty = pos_mgr.positions[ticker].quantity
            order = TradeOrder(
                ticker=ticker, market=market, direction=Direction.SELL,
                quantity=qty, stop_loss_price=0, take_profit_price=0,
                ai_proposal_id="final", risk_check_id="final",
            )
            executor = OrderExecutor(broker)
            trade_result = executor.execute(order)
            if trade_result.status.value == "FILLED":
                trades_log.append({
                    "date": str(df.index[-1].date()) if hasattr(df.index[-1], 'date') else str(df.index[-1]),
                    "direction": "SELL",
                    "reason": "backtest_end",
                    "price": trade_result.filled_price,
                    "quantity": trade_result.filled_quantity,
                })

        final_balance = broker.get_balance()
        metrics = calculate_metrics(
            daily_values=daily_values,
            trades=trades_log,
            initial_cash=self.initial_cash,
            final_value=final_balance["total_value"],
        )

        return {
            "ticker": ticker,
            "market": market.value,
            "period": f"{df.index[window].date()} ~ {df.index[-1].date()}" if hasattr(df.index[0], 'date') else "N/A",
            "initial_cash": self.initial_cash,
            "final_value": final_balance["total_value"],
            "metrics": metrics,
            "trades": trades_log,
            "proposals_count": len(proposals_log),
            "daily_values": daily_values,
        }

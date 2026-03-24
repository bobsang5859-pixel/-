"""포지션 추적 및 관리."""

import logging
from datetime import datetime

from core.models import Direction, MarketType, Position, TradeResult

log = logging.getLogger(__name__)


class PositionManager:
    """현재 포지션을 메모리에서 추적. DB와 동기화."""

    def __init__(self):
        self.positions: dict[str, Position] = {}  # ticker -> Position

    def update_from_trade(self, ticker: str, market: MarketType, result: TradeResult, direction: Direction, stop_loss_price: float, take_profit_price: float, sector: str = "") -> None:
        """거래 결과를 반영하여 포지션을 업데이트."""
        if result.status.value != "FILLED":
            return

        if direction == Direction.BUY:
            existing = self.positions.get(ticker)
            if existing:
                # 평균 매입가 재계산
                total_qty = existing.quantity + result.filled_quantity
                existing.avg_entry_price = (
                    existing.avg_entry_price * existing.quantity
                    + result.filled_price * result.filled_quantity
                ) / total_qty
                existing.quantity = total_qty
                existing.stop_loss_price = stop_loss_price
                existing.take_profit_price = take_profit_price
            else:
                self.positions[ticker] = Position(
                    ticker=ticker,
                    market=market,
                    quantity=result.filled_quantity,
                    avg_entry_price=result.filled_price,
                    current_price=result.filled_price,
                    stop_loss_price=stop_loss_price,
                    take_profit_price=take_profit_price,
                    sector=sector,
                )
            log.info(f"포지션 업데이트 (매수): {ticker} 총 {self.positions[ticker].quantity}주")

        elif direction == Direction.SELL:
            existing = self.positions.get(ticker)
            if not existing:
                log.warning(f"매도 대상 포지션 없음: {ticker}")
                return
            existing.quantity -= result.filled_quantity
            if existing.quantity <= 0:
                del self.positions[ticker]
                log.info(f"포지션 청산: {ticker}")
            else:
                log.info(f"포지션 업데이트 (매도): {ticker} 잔여 {existing.quantity}주")

    def update_prices(self, prices: dict[str, float]) -> None:
        """현재가 업데이트."""
        for ticker, price in prices.items():
            if ticker in self.positions:
                self.positions[ticker].current_price = price

    def get_portfolio_dict(self, cash: float) -> dict:
        """리스크 게이트에 전달할 포트폴리오 딕셔너리 생성."""
        positions_list = [
            {
                "ticker": pos.ticker,
                "quantity": pos.quantity,
                "current_price": pos.current_price,
                "avg_entry_price": pos.avg_entry_price,
                "sector": pos.sector,
            }
            for pos in self.positions.values()
        ]
        invested = sum(p["quantity"] * p["current_price"] for p in positions_list)
        return {
            "positions": positions_list,
            "cash": cash,
            "total_value": cash + invested,
        }

    def check_stop_loss_take_profit(self) -> list[dict]:
        """손절/익절 도달 종목 확인."""
        triggers = []
        for ticker, pos in self.positions.items():
            if pos.current_price <= pos.stop_loss_price:
                triggers.append({
                    "ticker": ticker,
                    "reason": "stop_loss",
                    "price": pos.current_price,
                    "trigger_price": pos.stop_loss_price,
                })
            elif pos.current_price >= pos.take_profit_price:
                triggers.append({
                    "ticker": ticker,
                    "reason": "take_profit",
                    "price": pos.current_price,
                    "trigger_price": pos.take_profit_price,
                })
        return triggers

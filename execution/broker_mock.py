"""모의 브로커. 테스트 및 백테스팅용."""

import logging
from datetime import datetime
from uuid import uuid4

from core.models import OrderStatus, TradeOrder, TradeResult
from execution.broker_base import BrokerBase

log = logging.getLogger(__name__)


class MockBroker(BrokerBase):
    """
    모의 거래 브로커.
    - 실제 API 호출 없이 주문을 시뮬레이션
    - 슬리피지: 0.1%
    - 수수료: 0.015%
    """

    def __init__(
        self,
        initial_cash: float = 5_000_000,
        slippage_pct: float = 0.001,
        commission_pct: float = 0.00015,
    ):
        self.cash = initial_cash
        self.positions: dict[str, dict] = {}  # ticker -> {quantity, avg_price}
        self.orders: dict[str, dict] = {}
        self.slippage_pct = slippage_pct
        self.commission_pct = commission_pct
        self._prices: dict[str, float] = {}  # 시뮬레이션용 가격 설정

    def set_price(self, ticker: str, price: float) -> None:
        """시뮬레이션용 현재가 설정."""
        self._prices[ticker] = price

    def place_order(self, order: TradeOrder) -> TradeResult:
        """주문 실행 (모의)."""
        price = self._prices.get(order.ticker)
        if price is None:
            return TradeResult(
                order_id=order.order_id,
                status=OrderStatus.FAILED,
                notes=f"가격 정보 없음: {order.ticker}",
            )

        # 슬리피지 적용
        if order.direction.value == "BUY":
            filled_price = price * (1 + self.slippage_pct)
        else:
            filled_price = price * (1 - self.slippage_pct)

        total_cost = filled_price * order.quantity
        commission = total_cost * self.commission_pct

        # 매수 시 현금 확인
        if order.direction.value == "BUY":
            if self.cash < total_cost + commission:
                return TradeResult(
                    order_id=order.order_id,
                    status=OrderStatus.REJECTED,
                    notes="현금 부족",
                )
            self.cash -= total_cost + commission
            pos = self.positions.get(order.ticker, {"quantity": 0, "avg_price": 0})
            total_qty = pos["quantity"] + order.quantity
            if total_qty > 0:
                pos["avg_price"] = (
                    pos["avg_price"] * pos["quantity"] + filled_price * order.quantity
                ) / total_qty
            pos["quantity"] = total_qty
            self.positions[order.ticker] = pos

        elif order.direction.value == "SELL":
            pos = self.positions.get(order.ticker)
            if not pos or pos["quantity"] < order.quantity:
                return TradeResult(
                    order_id=order.order_id,
                    status=OrderStatus.REJECTED,
                    notes="보유 수량 부족",
                )
            self.cash += total_cost - commission
            pos["quantity"] -= order.quantity
            if pos["quantity"] == 0:
                del self.positions[order.ticker]
            else:
                self.positions[order.ticker] = pos

        broker_order_id = str(uuid4())[:8]
        self.orders[broker_order_id] = {
            "order_id": order.order_id,
            "status": "FILLED",
            "filled_price": filled_price,
        }

        log.info(
            f"[MockBroker] {order.direction.value} {order.ticker} "
            f"x{order.quantity} @ {filled_price:.2f} (수수료: {commission:.0f})"
        )

        return TradeResult(
            order_id=order.order_id,
            status=OrderStatus.FILLED,
            filled_quantity=order.quantity,
            filled_price=round(filled_price, 2),
            commission=round(commission, 2),
            executed_at=datetime.now(),
            broker_order_id=broker_order_id,
        )

    def get_order_status(self, broker_order_id: str) -> dict:
        return self.orders.get(broker_order_id, {"status": "UNKNOWN"})

    def get_balance(self) -> dict:
        positions_list = [
            {
                "ticker": ticker,
                "quantity": pos["quantity"],
                "avg_price": pos["avg_price"],
                "current_price": self._prices.get(ticker, pos["avg_price"]),
            }
            for ticker, pos in self.positions.items()
        ]
        invested = sum(
            p["quantity"] * p["current_price"] for p in positions_list
        )
        return {
            "cash": self.cash,
            "positions": positions_list,
            "total_value": self.cash + invested,
        }

    def get_current_price(self, ticker: str) -> float:
        return self._prices.get(ticker, 0.0)

    def cancel_order(self, broker_order_id: str) -> bool:
        if broker_order_id in self.orders:
            self.orders[broker_order_id]["status"] = "CANCELLED"
            return True
        return False

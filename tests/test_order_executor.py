"""주문 실행기 테스트."""

import pytest

from core.exceptions import DuplicateOrderError
from core.models import Direction, MarketType, TradeOrder
from execution.broker_mock import MockBroker
from execution.order_executor import OrderExecutor


class TestOrderExecutor:
    def test_execute_order(self):
        """정상 주문 실행."""
        broker = MockBroker(initial_cash=1_000_000)
        broker.set_price("AAPL", 200.0)
        executor = OrderExecutor(broker)

        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=5, stop_loss_price=196.0, take_profit_price=210.0,
            ai_proposal_id="t", risk_check_id="t",
        )
        result = executor.execute(order)
        assert result.status.value == "FILLED"

    def test_duplicate_order_rejected(self):
        """중복 주문 거절."""
        broker = MockBroker(initial_cash=1_000_000)
        broker.set_price("AAPL", 200.0)
        executor = OrderExecutor(broker)

        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=5, stop_loss_price=196.0, take_profit_price=210.0,
            ai_proposal_id="t", risk_check_id="t",
        )
        executor.execute(order)

        with pytest.raises(DuplicateOrderError):
            executor.execute(order)

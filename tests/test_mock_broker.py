"""모의 브로커 테스트."""

import pytest

from core.models import Direction, MarketType, TradeOrder
from execution.broker_mock import MockBroker


class TestMockBroker:
    def test_buy_order(self):
        """매수 주문 정상 체결."""
        broker = MockBroker(initial_cash=1_000_000)
        broker.set_price("AAPL", 200.0)

        order = TradeOrder(
            ticker="AAPL",
            market=MarketType.US,
            direction=Direction.BUY,
            quantity=10,
            stop_loss_price=196.0,
            take_profit_price=210.0,
            ai_proposal_id="test",
            risk_check_id="test",
        )
        result = broker.place_order(order)

        assert result.status.value == "FILLED"
        assert result.filled_quantity == 10
        assert result.filled_price > 200.0  # 슬리피지
        assert broker.cash < 1_000_000

    def test_sell_order(self):
        """매도 주문 정상 체결."""
        broker = MockBroker(initial_cash=1_000_000)
        broker.set_price("AAPL", 200.0)

        # 먼저 매수
        buy_order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=10, stop_loss_price=196.0, take_profit_price=210.0,
            ai_proposal_id="t", risk_check_id="t",
        )
        broker.place_order(buy_order)

        # 매도
        sell_order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.SELL,
            quantity=10, stop_loss_price=196.0, take_profit_price=210.0,
            ai_proposal_id="t", risk_check_id="t",
        )
        result = broker.place_order(sell_order)

        assert result.status.value == "FILLED"
        assert "AAPL" not in broker.positions

    def test_reject_insufficient_cash(self):
        """현금 부족 시 거절."""
        broker = MockBroker(initial_cash=100)
        broker.set_price("AAPL", 200.0)

        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=10, stop_loss_price=196.0, take_profit_price=210.0,
            ai_proposal_id="t", risk_check_id="t",
        )
        result = broker.place_order(order)
        assert result.status.value == "REJECTED"

    def test_reject_insufficient_shares(self):
        """보유 수량 부족 시 매도 거절."""
        broker = MockBroker(initial_cash=1_000_000)
        broker.set_price("AAPL", 200.0)

        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.SELL,
            quantity=10, stop_loss_price=196.0, take_profit_price=210.0,
            ai_proposal_id="t", risk_check_id="t",
        )
        result = broker.place_order(order)
        assert result.status.value == "REJECTED"

    def test_balance(self):
        """잔고 조회."""
        broker = MockBroker(initial_cash=1_000_000)
        broker.set_price("AAPL", 200.0)

        balance = broker.get_balance()
        assert balance["cash"] == 1_000_000
        assert balance["total_value"] == 1_000_000
        assert len(balance["positions"]) == 0

    def test_no_price_fails(self):
        """가격 정보 없으면 실패."""
        broker = MockBroker()
        order = TradeOrder(
            ticker="UNKNOWN", market=MarketType.US, direction=Direction.BUY,
            quantity=1, stop_loss_price=0, take_profit_price=0,
            ai_proposal_id="t", risk_check_id="t",
        )
        result = broker.place_order(order)
        assert result.status.value == "FAILED"

"""실행 에이전트. 주문 실행 + 체결 확인을 자율 수행."""

import logging

from agents.base import BaseAgent, Tool
from core.models import Direction, MarketType, TradeOrder
from execution.broker_mock import MockBroker
from execution.order_executor import OrderExecutor

log = logging.getLogger(__name__)

# 공유 브로커 인스턴스
_broker = MockBroker(initial_cash=10_000_000)


def tool_get_balance() -> dict:
    """계좌 잔고를 조회한다."""
    return _broker.get_balance()


def tool_place_buy_order(ticker: str, quantity: int, stop_loss_price: float, take_profit_price: float) -> dict:
    """매수 주문을 실행한다."""
    price = _broker.get_current_price(ticker)
    if price <= 0:
        _broker.set_price(ticker, 250.0)  # fallback

    order = TradeOrder(
        ticker=ticker, market=MarketType.US, direction=Direction.BUY,
        quantity=quantity,
        stop_loss_price=stop_loss_price,
        take_profit_price=take_profit_price,
        ai_proposal_id="agent", risk_check_id="agent",
    )
    executor = OrderExecutor(_broker)
    result = executor.execute(order)
    return {
        "status": result.status.value,
        "filled_qty": result.filled_quantity,
        "filled_price": result.filled_price,
        "commission": result.commission,
    }


def tool_place_sell_order(ticker: str, quantity: int) -> dict:
    """매도 주문을 실행한다."""
    order = TradeOrder(
        ticker=ticker, market=MarketType.US, direction=Direction.SELL,
        quantity=quantity,
        stop_loss_price=0, take_profit_price=0,
        ai_proposal_id="agent", risk_check_id="agent",
    )
    executor = OrderExecutor(_broker)
    result = executor.execute(order)
    return {
        "status": result.status.value,
        "filled_qty": result.filled_quantity,
        "filled_price": result.filled_price,
    }


def tool_set_price(ticker: str, price: float) -> dict:
    """종목 가격을 설정한다 (모의 브로커)."""
    _broker.set_price(ticker, price)
    return {"ticker": ticker, "price": price, "set": True}


TOOLS = [
    Tool(
        name="get_balance",
        description="계좌 잔고(현금, 포지션, 총 자산)를 조회한다",
        parameters={},
        function=tool_get_balance,
    ),
    Tool(
        name="place_buy_order",
        description="매수 주문을 실행한다",
        parameters={
            "ticker": "종목코드", "quantity": "수량(정수)",
            "stop_loss_price": "손절가", "take_profit_price": "익절가",
        },
        function=tool_place_buy_order,
    ),
    Tool(
        name="place_sell_order",
        description="매도 주문을 실행한다",
        parameters={"ticker": "종목코드", "quantity": "수량(정수)"},
        function=tool_place_sell_order,
    ),
    Tool(
        name="set_price",
        description="모의 브로커에서 종목 가격을 설정한다",
        parameters={"ticker": "종목코드", "price": "가격"},
        function=tool_set_price,
    ),
]


def create_execution_agent() -> BaseAgent:
    return BaseAgent(
        name="실행 에이전트",
        role="주문 실행 전문가. 승인된 거래를 정확하게 실행하고 체결을 확인합니다. 잔고를 확인하고 주문 상태를 추적합니다.",
        tools=TOOLS,
        max_iterations=3,
    )

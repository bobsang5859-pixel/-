"""주문 실행기. 멱등성 보장 + 재시도."""

import logging
from datetime import datetime

from core.exceptions import DuplicateOrderError, OrderExecutionError
from core.models import TradeOrder, TradeResult
from execution.broker_base import BrokerBase

log = logging.getLogger(__name__)


class OrderExecutor:
    """
    주문 실행.
    - 멱등성: 같은 order_id로 두 번 주문하면 두 번째는 거절
    - 재시도: 네트워크 오류 시 최대 2회 재시도
    """

    def __init__(self, broker: BrokerBase, max_retries: int = 2):
        self.broker = broker
        self.max_retries = max_retries
        self._executed_orders: set[str] = set()  # 멱등성 키

    def execute(self, order: TradeOrder) -> TradeResult:
        """주문을 실행한다."""
        # 멱등성 체크
        if order.order_id in self._executed_orders:
            raise DuplicateOrderError(f"중복 주문: {order.order_id}")

        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                result = self.broker.place_order(order)
                self._executed_orders.add(order.order_id)

                if result.status.value == "FILLED":
                    log.info(
                        f"주문 체결: {order.ticker} {order.direction.value} "
                        f"x{result.filled_quantity} @ {result.filled_price}"
                    )
                elif result.status.value in ("REJECTED", "FAILED"):
                    log.warning(
                        f"주문 실패: {order.ticker} {result.status.value} - {result.notes}"
                    )

                return result

            except Exception as e:
                last_error = e
                log.error(
                    f"주문 실행 에러 (시도 {attempt + 1}/{self.max_retries + 1}): {e}"
                )
                if attempt >= self.max_retries:
                    break

        raise OrderExecutionError(
            f"주문 실행 실패 ({self.max_retries + 1}회 시도): {last_error}"
        )

"""브로커 추상 인터페이스. 모든 증권사 API는 이 인터페이스를 구현한다."""

from abc import ABC, abstractmethod

from core.models import TradeOrder, TradeResult


class BrokerBase(ABC):
    """증권사 API 추상 인터페이스."""

    @abstractmethod
    def place_order(self, order: TradeOrder) -> TradeResult:
        """주문 실행."""
        ...

    @abstractmethod
    def get_order_status(self, broker_order_id: str) -> dict:
        """주문 상태 조회."""
        ...

    @abstractmethod
    def get_balance(self) -> dict:
        """잔고 조회. Returns: {cash: float, positions: [...]}"""
        ...

    @abstractmethod
    def get_current_price(self, ticker: str) -> float:
        """현재가 조회."""
        ...

    @abstractmethod
    def cancel_order(self, broker_order_id: str) -> bool:
        """주문 취소."""
        ...

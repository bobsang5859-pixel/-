"""포지션 사이저. 고정 비율(Fixed Fractional) 방식 + AI 신뢰도 반영."""

from core.models import AIProposal, RiskCheckResult
from risk.gate import RiskLimits


class PositionSizer:
    """
    포지션 크기 결정.
    원칙: 한 거래의 최대 손실이 자산의 2%를 넘지 않도록.
    """

    def __init__(self, limits: RiskLimits | None = None):
        self.limits = limits or RiskLimits()

    def calculate_quantity(
        self,
        proposal: AIProposal,
        risk_check: RiskCheckResult,
        current_price: float,
        total_value: float,
        cash: float,
    ) -> int:
        """적정 매수 수량을 계산한다."""
        if risk_check.status != "PASSED":
            return 0

        if current_price <= 0:
            return 0

        # 1. 손절폭 기반 수량 (핵심)
        stop_loss_per_share = current_price * proposal.stop_loss_pct
        if stop_loss_per_share <= 0:
            return 0

        max_risk_amount = total_value * self.limits.max_single_trade_loss_pct
        qty_by_risk = int(max_risk_amount / stop_loss_per_share)

        # 2. 최대 비중 기반 수량
        max_position_value = total_value * self.limits.max_position_pct
        qty_by_concentration = int(max_position_value / current_price)

        # 3. 현금 여력 기반 수량
        available_cash = cash - (total_value * self.limits.min_cash_pct)
        if available_cash <= 0:
            return 0
        qty_by_cash = int(available_cash / current_price)

        # 4. 세 가지 중 최솟값
        quantity = min(qty_by_risk, qty_by_concentration, qty_by_cash)

        # 5. 신뢰도 반영
        if proposal.confidence < self.limits.max_confidence_for_full:
            quantity = max(1, quantity // 2)

        return max(0, quantity)

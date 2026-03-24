"""포지션 사이저 테스트."""

import pytest

from core.models import AIProposal, Direction, RiskCheckResult
from risk.gate import RiskLimits
from risk.position_sizer import PositionSizer


def _make_proposal(**kwargs) -> AIProposal:
    defaults = {
        "ticker": "AAPL",
        "direction": Direction.BUY,
        "reasoning": "test",
        "confidence": 0.85,
        "target_return_pct": 0.03,
        "stop_loss_pct": 0.02,
        "time_horizon": "short",
    }
    defaults.update(kwargs)
    return AIProposal(**defaults)


def _make_risk_result(status="PASSED", **kwargs) -> RiskCheckResult:
    proposal = kwargs.pop("proposal", _make_proposal())
    defaults = {
        "status": status,
        "proposal": proposal,
        "checks_performed": ["test"],
        "max_loss_amount": 0,
        "max_loss_pct": 0,
        "position_concentration": 0,
        "cash_after_trade": 0,
    }
    defaults.update(kwargs)
    return RiskCheckResult(**defaults)


class TestPositionSizer:
    def test_zero_quantity_when_rejected(self):
        """리스크 거절 시 수량 0."""
        sizer = PositionSizer()
        result = _make_risk_result(status="REJECTED")
        qty = sizer.calculate_quantity(
            _make_proposal(), result, current_price=200,
            total_value=10_000_000, cash=8_000_000,
        )
        assert qty == 0

    def test_quantity_limited_by_risk(self):
        """손절폭 기반 수량 제한."""
        sizer = PositionSizer()
        proposal = _make_proposal(stop_loss_pct=0.02, confidence=0.85)
        result = _make_risk_result(proposal=proposal)

        qty = sizer.calculate_quantity(
            proposal, result, current_price=200,
            total_value=10_000_000, cash=8_000_000,
        )
        # max_risk = 10M * 0.02 = 200K
        # stop_loss_per_share = 200 * 0.02 = 4
        # qty_by_risk = 200K / 4 = 50000
        # qty_by_concentration = 10M * 0.15 / 200 = 7500
        # qty_by_cash = (8M - 2M) / 200 = 30000
        # min(50000, 7500, 30000) = 7500
        assert qty == 7500

    def test_half_quantity_for_low_confidence(self):
        """신뢰도 낮으면 수량 50%."""
        sizer = PositionSizer()
        proposal = _make_proposal(stop_loss_pct=0.02, confidence=0.72)
        result = _make_risk_result(proposal=proposal)

        qty = sizer.calculate_quantity(
            proposal, result, current_price=200,
            total_value=10_000_000, cash=8_000_000,
        )
        # 7500 // 2 = 3750
        assert qty == 3750

    def test_zero_when_no_cash_available(self):
        """현금 여력 없으면 수량 0."""
        sizer = PositionSizer()
        result = _make_risk_result()
        qty = sizer.calculate_quantity(
            _make_proposal(), result, current_price=200,
            total_value=10_000_000, cash=2_000_000,  # 20% = 최소 유지
        )
        assert qty == 0

    def test_zero_when_price_is_zero(self):
        """가격 0이면 수량 0."""
        sizer = PositionSizer()
        result = _make_risk_result()
        qty = sizer.calculate_quantity(
            _make_proposal(), result, current_price=0,
            total_value=10_000_000, cash=8_000_000,
        )
        assert qty == 0

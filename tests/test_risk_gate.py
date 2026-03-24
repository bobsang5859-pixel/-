"""리스크 게이트 단위 테스트."""

import pytest

from core.models import AIProposal, Direction
from risk.gate import RiskGate, RiskLimits


def _make_proposal(**kwargs) -> AIProposal:
    """테스트용 AI 제안 생성 헬퍼."""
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


def _make_portfolio(
    cash: float = 8_000_000,
    total_value: float = 10_000_000,
    positions: list | None = None,
) -> dict:
    return {
        "cash": cash,
        "total_value": total_value,
        "positions": positions or [],
    }


class TestRiskGate:
    """리스크 게이트 테스트."""

    def test_pass_valid_proposal(self):
        """모든 조건 충족 시 통과."""
        gate = RiskGate()
        proposal = _make_proposal()
        portfolio = _make_portfolio()

        result = gate.check(proposal, current_price=200, portfolio=portfolio)
        assert result.status == "PASSED"

    def test_reject_low_confidence(self):
        """AI 신뢰도 미달 시 거절."""
        gate = RiskGate()
        proposal = _make_proposal(confidence=0.50)
        portfolio = _make_portfolio()

        result = gate.check(proposal, current_price=200, portfolio=portfolio)
        assert result.status == "REJECTED"
        assert any("신뢰도" in f for f in result.failures)

    def test_reject_max_positions_reached(self):
        """포지션 수 초과 시 거절."""
        gate = RiskGate(RiskLimits(max_positions=2))
        proposal = _make_proposal()
        positions = [
            {"ticker": "MSFT", "quantity": 10, "current_price": 400},
            {"ticker": "GOOGL", "quantity": 5, "current_price": 170},
        ]
        portfolio = _make_portfolio(positions=positions)

        result = gate.check(proposal, current_price=200, portfolio=portfolio)
        assert result.status == "REJECTED"
        assert any("포지션 수" in f for f in result.failures)

    def test_reject_cash_below_minimum(self):
        """현금 비중 미달 시 거절."""
        gate = RiskGate()
        # 현금 15% — 매수하면 20% 미만
        portfolio = _make_portfolio(cash=1_500_000, total_value=10_000_000)

        proposal = _make_proposal()
        result = gate.check(proposal, current_price=200, portfolio=portfolio)
        assert result.status == "REJECTED"
        assert any("현금 비중" in f for f in result.failures)

    def test_reject_high_correlation(self):
        """상관관계 높은 종목 동시 진입 거절."""
        gate = RiskGate()
        positions = [
            {"ticker": "MSFT", "quantity": 10, "current_price": 400},
        ]
        portfolio = _make_portfolio(positions=positions)
        corr_map = {("AAPL", "MSFT"): 0.85}

        result = gate.check(
            _make_proposal(),
            current_price=200,
            portfolio=portfolio,
            correlation_map=corr_map,
        )
        assert result.status == "REJECTED"
        assert any("상관계수" in f for f in result.failures)

    def test_reject_daily_loss_exceeded(self):
        """일일 손실 한도 초과 시 거절."""
        gate = RiskGate()
        portfolio = _make_portfolio()

        result = gate.check(
            _make_proposal(),
            current_price=200,
            portfolio=portfolio,
            today_loss=600_000,  # 6% of 10M
        )
        assert result.status == "REJECTED"
        assert any("누적 손실" in f for f in result.failures)

    def test_warning_for_medium_confidence(self):
        """신뢰도 0.65~0.80이면 통과하되 경고."""
        gate = RiskGate()
        proposal = _make_proposal(confidence=0.72)
        portfolio = _make_portfolio()

        result = gate.check(proposal, current_price=200, portfolio=portfolio)
        assert result.status == "PASSED"
        assert any("50% 제한" in w for w in result.warnings)

    def test_sell_always_passes_cash_check(self):
        """SELL은 현금 비중 체크를 통과해야 한다."""
        gate = RiskGate()
        proposal = _make_proposal(direction=Direction.SELL)
        positions = [{"ticker": "AAPL", "quantity": 50, "current_price": 200}]
        portfolio = _make_portfolio(cash=500_000, total_value=10_500_000, positions=positions)

        result = gate.check(proposal, current_price=200, portfolio=portfolio)
        # SELL은 현금 비중 체크에서 거절되지 않아야 함
        cash_failures = [f for f in result.failures if "현금 비중" in f]
        assert len(cash_failures) == 0

    def test_reject_zero_total_value(self):
        """총 자산 0이면 거절."""
        gate = RiskGate()
        portfolio = _make_portfolio(cash=0, total_value=0)

        result = gate.check(_make_proposal(), current_price=200, portfolio=portfolio)
        assert result.status == "REJECTED"

    def test_concentration_limit(self):
        """종목 집중도 초과 시 거절."""
        gate = RiskGate(RiskLimits(max_position_pct=0.10))
        positions = [
            {"ticker": "AAPL", "quantity": 50, "current_price": 200},  # 이미 10,000
        ]
        portfolio = _make_portfolio(
            cash=8_000_000, total_value=10_000_000, positions=positions
        )

        result = gate.check(
            _make_proposal(), current_price=200, portfolio=portfolio
        )
        assert result.status == "REJECTED"
        assert any("집중도" in f for f in result.failures)

"""Pydantic 모델 검증 테스트."""

import pytest
from pydantic import ValidationError

from core.models import AIProposal, Direction, IndicatorPacket, MarketType


class TestAIProposal:
    def test_valid_proposal(self):
        p = AIProposal(
            ticker="AAPL",
            direction=Direction.BUY,
            reasoning="test",
            confidence=0.85,
            target_return_pct=0.03,
            stop_loss_pct=0.02,
            time_horizon="short",
        )
        assert p.confidence == 0.85
        assert p.direction == Direction.BUY

    def test_confidence_out_of_range(self):
        with pytest.raises(ValidationError):
            AIProposal(
                ticker="AAPL", direction=Direction.BUY, reasoning="test",
                confidence=1.5, target_return_pct=0.03,
                stop_loss_pct=0.02, time_horizon="short",
            )

    def test_negative_confidence(self):
        with pytest.raises(ValidationError):
            AIProposal(
                ticker="AAPL", direction=Direction.BUY, reasoning="test",
                confidence=-0.1, target_return_pct=0.03,
                stop_loss_pct=0.02, time_horizon="short",
            )

    def test_stop_loss_must_be_positive(self):
        with pytest.raises(ValidationError):
            AIProposal(
                ticker="AAPL", direction=Direction.BUY, reasoning="test",
                confidence=0.5, target_return_pct=0.03,
                stop_loss_pct=0, time_horizon="short",
            )

    def test_confidence_rounded(self):
        p = AIProposal(
            ticker="AAPL", direction=Direction.BUY, reasoning="test",
            confidence=0.85678, target_return_pct=0.03,
            stop_loss_pct=0.02, time_horizon="short",
        )
        assert p.confidence == 0.857


class TestIndicatorPacket:
    def test_rsi_range_validation(self):
        with pytest.raises(ValidationError):
            IndicatorPacket(
                ticker="AAPL", market=MarketType.US,
                timestamp="2026-01-01T00:00:00",
                current_price=200, prev_close=198, change_pct=1.0,
                volume=1000000, avg_volume_20d=900000,
                rsi_14=150,  # invalid
                macd_value=1, macd_signal=0.5, macd_histogram=0.5,
                bb_upper=210, bb_middle=200, bb_lower=190, bb_pct_b=0.5,
                atr_20=3.5, ma_5=201, ma_20=199, ma_60=195, ma_120=190,
                obv=50000000, trend_short="up", trend_medium="up",
                golden_cross=False, death_cross=False,
            )

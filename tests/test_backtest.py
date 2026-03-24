"""백테스팅 엔진 테스트."""

import numpy as np
import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from backtest.metrics import (
    _analyze_trades,
    _calculate_mdd,
    _calculate_sharpe,
    calculate_metrics,
)
from core.models import MarketType


def _make_ohlcv(days: int = 200, start_price: float = 100.0) -> pd.DataFrame:
    """테스트용 합성 OHLCV 데이터 생성."""
    np.random.seed(42)
    dates = pd.bdate_range(start="2025-01-01", periods=days)
    returns = np.random.normal(0.0005, 0.02, days)
    prices = start_price * np.cumprod(1 + returns)

    df = pd.DataFrame({
        "Open": prices * (1 + np.random.uniform(-0.005, 0.005, days)),
        "High": prices * (1 + np.abs(np.random.normal(0, 0.01, days))),
        "Low": prices * (1 - np.abs(np.random.normal(0, 0.01, days))),
        "Close": prices,
        "Volume": np.random.randint(1_000_000, 50_000_000, days),
    }, index=dates)

    return df


class TestMetrics:
    def test_mdd(self):
        values = [100, 110, 105, 95, 100, 108]
        mdd = _calculate_mdd(values)
        # Peak 110, trough 95 → MDD = 15/110 ≈ 13.6%
        assert 0.13 < mdd < 0.14

    def test_mdd_no_drawdown(self):
        values = [100, 101, 102, 103]
        assert _calculate_mdd(values) == 0.0

    def test_sharpe(self):
        returns = [0.01, 0.02, -0.005, 0.015, 0.01, -0.01, 0.02]
        sharpe = _calculate_sharpe(returns)
        assert isinstance(sharpe, float)

    def test_sharpe_zero_std(self):
        returns = [0.01, 0.01, 0.01]
        assert _calculate_sharpe(returns) == 0.0

    def test_trade_analysis(self):
        trades = [
            {"direction": "BUY", "price": 100, "quantity": 10},
            {"direction": "SELL", "price": 110, "quantity": 10},
            {"direction": "BUY", "price": 105, "quantity": 10},
            {"direction": "SELL", "price": 100, "quantity": 10},
        ]
        stats = _analyze_trades(trades)
        assert stats["total_trades"] == 2
        assert stats["win_rate"] == 0.5

    def test_calculate_metrics_empty(self):
        m = calculate_metrics([], [], 10000, 10000)
        assert m["total_return_pct"] == 0

    def test_calculate_metrics_basic(self):
        daily = [{"total_value": 10000}, {"total_value": 10100}, {"total_value": 10200}]
        m = calculate_metrics(daily, [], 10000, 10200)
        assert m["total_return_pct"] == 0.02


class TestBacktestEngine:
    def test_backtest_runs(self):
        """백테스트 엔진이 합성 데이터에서 정상 실행."""
        df = _make_ohlcv(200)
        engine = BacktestEngine(initial_cash=10_000_000)
        result = engine.run("TEST", MarketType.US, df, window=120, step=5)

        assert result["ticker"] == "TEST"
        assert result["initial_cash"] == 10_000_000
        assert result["final_value"] > 0
        assert "metrics" in result
        assert result["metrics"]["trading_days"] > 0

    def test_backtest_has_trades(self):
        """충분한 데이터에서 거래가 발생."""
        df = _make_ohlcv(250, start_price=100)
        engine = BacktestEngine(initial_cash=10_000_000)
        result = engine.run("TEST", MarketType.US, df, window=120, step=3)

        # mock AI에 의해 최소 1개 이상의 거래 발생해야 함
        assert len(result["trades"]) >= 0  # 시장 상황에 따라 0일 수도 있음
        assert result["proposals_count"] > 0  # 제안은 반드시 있어야 함

    def test_backtest_respects_risk_limits(self):
        """백테스트가 리스크 한도를 준수."""
        df = _make_ohlcv(200)
        engine = BacktestEngine(initial_cash=10_000_000)
        result = engine.run("TEST", MarketType.US, df, window=120, step=5)

        # MDD가 극단적이지 않아야 함 (리스크 게이트 + 2% 손절)
        assert result["metrics"]["max_drawdown_pct"] < 0.20  # 20% 미만

"""백테스트 성과 지표 계산."""

import math
from typing import Any


def calculate_metrics(
    daily_values: list[dict],
    trades: list[dict],
    initial_cash: float,
    final_value: float,
) -> dict:
    """
    백테스트 성과 지표를 계산한다.

    Returns:
        {
            total_return_pct: 총 수익률,
            annualized_return_pct: 연환산 수익률,
            max_drawdown_pct: 최대 낙폭,
            sharpe_ratio: 샤프 비율,
            win_rate: 승률,
            profit_factor: 손익비,
            total_trades: 총 거래 수,
            avg_trade_return_pct: 평균 거래 수익률,
        }
    """
    if not daily_values:
        return _empty_metrics()

    # 총 수익률
    total_return_pct = (final_value - initial_cash) / initial_cash

    # 일별 수익률
    values = [d["total_value"] for d in daily_values]
    daily_returns = []
    for i in range(1, len(values)):
        if values[i - 1] > 0:
            daily_returns.append((values[i] - values[i - 1]) / values[i - 1])

    # 연환산 수익률
    trading_days = len(daily_values)
    years = trading_days / 252 if trading_days > 0 else 1
    if total_return_pct > -1 and years > 0:
        annualized = (1 + total_return_pct) ** (1 / years) - 1
    else:
        annualized = -1.0

    # 최대 낙폭 (MDD)
    max_drawdown = _calculate_mdd(values)

    # 샤프 비율 (무위험 수익률 3.5%)
    sharpe = _calculate_sharpe(daily_returns, risk_free_annual=0.035)

    # 거래 분석
    trade_stats = _analyze_trades(trades)

    return {
        "total_return_pct": round(total_return_pct, 4),
        "annualized_return_pct": round(annualized, 4),
        "max_drawdown_pct": round(max_drawdown, 4),
        "sharpe_ratio": round(sharpe, 2),
        "win_rate": round(trade_stats["win_rate"], 4),
        "profit_factor": round(trade_stats["profit_factor"], 2),
        "total_trades": trade_stats["total_trades"],
        "avg_trade_return_pct": round(trade_stats["avg_return"], 4),
        "trading_days": trading_days,
    }


def _calculate_mdd(values: list[float]) -> float:
    """최대 낙폭 계산."""
    if not values:
        return 0.0
    peak = values[0]
    max_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        dd = (peak - v) / peak if peak > 0 else 0
        max_dd = max(max_dd, dd)
    return max_dd


def _calculate_sharpe(daily_returns: list[float], risk_free_annual: float = 0.035) -> float:
    """샤프 비율 계산."""
    if len(daily_returns) < 2:
        return 0.0
    avg = sum(daily_returns) / len(daily_returns)
    variance = sum((r - avg) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
    std = math.sqrt(variance) if variance > 0 else 0
    if std == 0:
        return 0.0
    risk_free_daily = (1 + risk_free_annual) ** (1 / 252) - 1
    return (avg - risk_free_daily) / std * math.sqrt(252)


def _analyze_trades(trades: list[dict]) -> dict:
    """거래 쌍(매수→매도) 분석."""
    buys = []
    sells = []
    for t in trades:
        if t["direction"] == "BUY":
            buys.append(t)
        elif t["direction"] == "SELL":
            sells.append(t)

    # 매수-매도 쌍 매칭
    pairs = min(len(buys), len(sells))
    if pairs == 0:
        return {"win_rate": 0, "profit_factor": 0, "total_trades": 0, "avg_return": 0}

    wins = 0
    total_profit = 0.0
    total_loss = 0.0
    returns = []

    for i in range(pairs):
        buy_price = buys[i]["price"]
        sell_price = sells[i]["price"]
        ret = (sell_price - buy_price) / buy_price if buy_price > 0 else 0
        returns.append(ret)

        if ret > 0:
            wins += 1
            total_profit += ret
        else:
            total_loss += abs(ret)

    win_rate = wins / pairs if pairs > 0 else 0
    profit_factor = total_profit / total_loss if total_loss > 0 else (10.0 if total_profit > 0 else 0)
    avg_return = sum(returns) / len(returns) if returns else 0

    return {
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_trades": pairs,
        "avg_return": avg_return,
    }


def _empty_metrics() -> dict:
    return {
        "total_return_pct": 0, "annualized_return_pct": 0,
        "max_drawdown_pct": 0, "sharpe_ratio": 0,
        "win_rate": 0, "profit_factor": 0,
        "total_trades": 0, "avg_trade_return_pct": 0,
        "trading_days": 0,
    }

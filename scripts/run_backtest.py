"""다종목 백테스트 실행 스크립트."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

import yaml
import yfinance as yf

from backtest.engine import BacktestEngine
from backtest.report import print_report
from core.models import MarketType


def main():
    config_path = Path(__file__).parent.parent / "config" / "watchlist.yaml"
    with open(config_path, encoding="utf-8") as f:
        watchlist = yaml.safe_load(f)

    engine = BacktestEngine(initial_cash=10_000_000)
    results = []

    # US 종목
    for stock in watchlist.get("us_stocks", []):
        ticker = stock["ticker"]
        print(f"\n다운로드 중: {ticker}...")
        df = yf.download(ticker, period="1y", progress=False, auto_adjust=True)
        if df.empty or len(df) < 130:
            print(f"  {ticker}: 데이터 부족, 건너뜀")
            continue
        result = engine.run(ticker, MarketType.US, df, window=120, step=5)
        print_report(result)
        results.append(result)

    # KR 종목
    for stock in watchlist.get("kr_stocks", []):
        ticker = stock["ticker"]
        yf_ticker = f"{ticker}.KS"
        print(f"\n다운로드 중: {yf_ticker} ({stock.get('name', '')})...")
        df = yf.download(yf_ticker, period="1y", progress=False, auto_adjust=True)
        if df.empty or len(df) < 130:
            print(f"  {ticker}: 데이터 부족, 건너뜀")
            continue
        result = engine.run(ticker, MarketType.KR, df, window=120, step=5)
        print_report(result)
        results.append(result)

    # 종합 요약
    if results:
        print(f"\n{'='*60}")
        print(f"  종합 백테스트 요약 ({len(results)}종목)")
        print(f"{'='*60}")
        print(f"  {'종목':>8s} {'수익률':>8s} {'MDD':>8s} {'샤프':>6s} {'거래':>4s} {'승률':>6s}")
        print(f"  {'─'*46}")

        total_return = 0
        for r in results:
            m = r["metrics"]
            total_return += m["total_return_pct"]
            print(
                f"  {r['ticker']:>8s} "
                f"{m['total_return_pct']:>+7.2%} "
                f"{m['max_drawdown_pct']:>7.2%} "
                f"{m['sharpe_ratio']:>6.2f} "
                f"{m['total_trades']:>4d} "
                f"{m['win_rate']:>6.1%}"
            )

        avg_return = total_return / len(results)
        print(f"  {'─'*46}")
        print(f"  {'평균':>8s} {avg_return:>+7.2%}")
        print()


if __name__ == "__main__":
    main()

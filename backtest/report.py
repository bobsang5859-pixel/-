"""백테스트 리포트 생성."""


def print_report(result: dict) -> None:
    """백테스트 결과를 출력한다."""
    m = result["metrics"]

    print(f"\n{'='*60}")
    print(f"  백테스트 리포트: {result['ticker']} ({result['market']})")
    print(f"{'='*60}")
    print(f"  기간      : {result['period']}")
    print(f"  초기 자금  : {result['initial_cash']:>15,.0f}")
    print(f"  최종 가치  : {result['final_value']:>15,.0f}")
    print(f"{'─'*60}")
    print(f"  총 수익률        : {m['total_return_pct']:>+8.2%}")
    print(f"  연환산 수익률    : {m['annualized_return_pct']:>+8.2%}")
    print(f"  최대 낙폭 (MDD)  : {m['max_drawdown_pct']:>8.2%}")
    print(f"  샤프 비율        : {m['sharpe_ratio']:>8.2f}")
    print(f"{'─'*60}")
    print(f"  총 거래 수       : {m['total_trades']:>8d}회")
    print(f"  승률             : {m['win_rate']:>8.1%}")
    print(f"  손익비           : {m['profit_factor']:>8.2f}")
    print(f"  평균 거래 수익   : {m['avg_trade_return_pct']:>+8.2%}")
    print(f"  분석 일수        : {m['trading_days']:>8d}일")
    print(f"{'='*60}")

    if result["trades"]:
        print(f"\n  거래 내역 ({len(result['trades'])}건):")
        for t in result["trades"]:
            arrow = "▲" if t["direction"] == "BUY" else "▼"
            print(
                f"    {t['date']} {arrow} {t['direction']:4s} "
                f"x{t['quantity']:>5d} @ {t['price']:>10,.2f}  ({t['reason']})"
            )
    print()

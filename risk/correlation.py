"""포지션 간 상관관계 계산."""

import logging

import pandas as pd

log = logging.getLogger(__name__)


def calculate_correlation_matrix(
    price_data: dict[str, pd.Series],
    period: int = 60,
) -> dict[tuple[str, str], float]:
    """
    종목 간 상관관계 행렬을 계산한다.

    Args:
        price_data: {ticker: 종가 Series} 딕셔너리
        period: 상관관계 계산 기간 (일)

    Returns:
        {(ticker1, ticker2): correlation} 딕셔너리
    """
    if len(price_data) < 2:
        return {}

    # DataFrame으로 합치기
    df = pd.DataFrame(price_data).tail(period)

    # 수익률 계산
    returns = df.pct_change().dropna()

    if len(returns) < 10:
        log.warning(f"상관관계 계산에 충분한 데이터 부족 ({len(returns)}일)")
        return {}

    corr_matrix = returns.corr()

    result = {}
    tickers = list(price_data.keys())
    for i, t1 in enumerate(tickers):
        for t2 in tickers[i + 1:]:
            key = tuple(sorted([t1, t2]))
            try:
                result[key] = float(corr_matrix.loc[t1, t2])
            except KeyError:
                result[key] = 0.0

    return result

"""기술 지표 엔진. 모든 지표를 Python으로 계산. Claude에게 계산을 요청하지 않는다."""

import logging
from datetime import datetime

import numpy as np
import pandas as pd
from ta.momentum import RSIIndicator
from ta.trend import MACD, SMAIndicator
from ta.volatility import AverageTrueRange, BollingerBands
from ta.volume import OnBalanceVolumeIndicator

from core.constants import (
    ATR_PERIOD,
    BB_PERIOD,
    BB_STD,
    MACD_FAST,
    MACD_SIGNAL,
    MACD_SLOW,
    MIN_HISTORY_DAYS,
    RSI_PERIOD,
)
from core.exceptions import IndicatorCalculationError, InsufficientDataError
from core.models import IndicatorPacket, MarketType

log = logging.getLogger(__name__)


class TechnicalEngine:
    """
    모든 기술 지표를 Python으로 계산.
    Claude에게 계산을 요청하지 않는다. 절대로.
    """

    def calculate(
        self, ticker: str, market: MarketType, df: pd.DataFrame
    ) -> IndicatorPacket:
        """
        OHLCV DataFrame에서 기술 지표를 계산한다.

        Args:
            ticker: 종목 코드
            market: 시장 구분
            df: OHLCV DataFrame (최소 120일)

        Returns:
            IndicatorPacket: 코드로 계산된 정확한 지표 값
        """
        if len(df) < MIN_HISTORY_DAYS:
            raise InsufficientDataError(
                f"최소 {MIN_HISTORY_DAYS}일 데이터 필요. 현재: {len(df)}일"
            )

        try:
            return self._compute(ticker, market, df)
        except InsufficientDataError:
            raise
        except Exception as e:
            raise IndicatorCalculationError(
                f"기술 지표 계산 실패 ({ticker}): {e}"
            ) from e

    def _compute(
        self, ticker: str, market: MarketType, df: pd.DataFrame
    ) -> IndicatorPacket:
        close = df["Close"].squeeze()
        high = df["High"].squeeze()
        low = df["Low"].squeeze()
        volume = df["Volume"].squeeze()

        # RSI (14일)
        rsi_ind = RSIIndicator(close=close, window=RSI_PERIOD)
        rsi = rsi_ind.rsi()

        # MACD (12, 26, 9)
        macd_ind = MACD(
            close=close,
            window_slow=MACD_SLOW,
            window_fast=MACD_FAST,
            window_sign=MACD_SIGNAL,
        )
        macd_line = macd_ind.macd()
        macd_signal = macd_ind.macd_signal()
        macd_hist = macd_ind.macd_diff()

        # 볼린저 밴드 (20일, 2σ)
        bb_ind = BollingerBands(
            close=close, window=BB_PERIOD, window_dev=BB_STD
        )
        bb_upper_s = bb_ind.bollinger_hband()
        bb_middle_s = bb_ind.bollinger_mavg()
        bb_lower_s = bb_ind.bollinger_lband()
        bb_pctb_s = bb_ind.bollinger_pband()

        # ATR (20일)
        atr_ind = AverageTrueRange(
            high=high, low=low, close=close, window=ATR_PERIOD
        )
        atr = atr_ind.average_true_range()

        # 이동평균선
        ma_5 = SMAIndicator(close=close, window=5).sma_indicator()
        ma_20 = SMAIndicator(close=close, window=20).sma_indicator()
        ma_60 = SMAIndicator(close=close, window=60).sma_indicator()
        ma_120 = SMAIndicator(close=close, window=120).sma_indicator()

        # OBV
        obv_ind = OnBalanceVolumeIndicator(close=close, volume=volume)
        obv = obv_ind.on_balance_volume()

        # 현재 값 추출
        current_price = float(close.iloc[-1])
        prev_close = float(close.iloc[-2])
        ma_5_val = float(ma_5.iloc[-1])
        ma_20_val = float(ma_20.iloc[-1])
        ma_60_val = float(ma_60.iloc[-1])
        ma_120_val = float(ma_120.iloc[-1])

        # 추세 판단
        trend_short = self._determine_trend(current_price, ma_5_val, ma_20_val)
        trend_medium = self._determine_trend(current_price, ma_20_val, ma_60_val)

        # 골든크로스 / 데드크로스
        golden_cross = (
            float(ma_20.iloc[-1]) > float(ma_60.iloc[-1])
            and float(ma_20.iloc[-2]) <= float(ma_60.iloc[-2])
        )
        death_cross = (
            float(ma_20.iloc[-1]) < float(ma_60.iloc[-1])
            and float(ma_20.iloc[-2]) >= float(ma_60.iloc[-2])
        )

        bb_upper = float(bb_upper_s.iloc[-1])
        bb_lower = float(bb_lower_s.iloc[-1])
        bb_middle = float(bb_middle_s.iloc[-1])
        bb_pct_b = float(bb_pctb_s.iloc[-1])

        return IndicatorPacket(
            ticker=ticker,
            market=market,
            timestamp=datetime.now(),
            current_price=current_price,
            prev_close=prev_close,
            change_pct=round(
                (current_price - prev_close) / prev_close * 100, 2
            ),
            volume=int(volume.iloc[-1]),
            avg_volume_20d=int(volume.tail(20).mean()),
            rsi_14=float(rsi.iloc[-1]),
            macd_value=float(macd_line.iloc[-1]),
            macd_signal=float(macd_signal.iloc[-1]),
            macd_histogram=float(macd_hist.iloc[-1]),
            bb_upper=bb_upper,
            bb_middle=bb_middle,
            bb_lower=bb_lower,
            bb_pct_b=round(bb_pct_b, 4),
            atr_20=float(atr.iloc[-1]),
            ma_5=ma_5_val,
            ma_20=ma_20_val,
            ma_60=ma_60_val,
            ma_120=ma_120_val,
            obv=float(obv.iloc[-1]),
            trend_short=trend_short,
            trend_medium=trend_medium,
            golden_cross=golden_cross,
            death_cross=death_cross,
        )

    def _determine_trend(
        self, price: float, fast_ma: float, slow_ma: float
    ) -> str:
        """추세 판단: 명확한 규칙 기반."""
        if price > fast_ma > slow_ma:
            return "up"
        elif price < fast_ma < slow_ma:
            return "down"
        else:
            return "sideways"

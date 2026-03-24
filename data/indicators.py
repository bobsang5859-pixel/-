"""기술 지표 엔진. 모든 지표를 Python으로 계산. Claude에게 계산을 요청하지 않는다."""

import logging
from datetime import datetime

import pandas as pd
import pandas_ta as ta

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
        close = df["Close"]
        high = df["High"]
        low = df["Low"]
        volume = df["Volume"]

        # RSI
        rsi = ta.rsi(close, length=RSI_PERIOD)

        # MACD
        macd = ta.macd(close, fast=MACD_FAST, slow=MACD_SLOW, signal=MACD_SIGNAL)
        macd_col = f"MACD_{MACD_FAST}_{MACD_SLOW}_{MACD_SIGNAL}"
        macds_col = f"MACDs_{MACD_FAST}_{MACD_SLOW}_{MACD_SIGNAL}"
        macdh_col = f"MACDh_{MACD_FAST}_{MACD_SLOW}_{MACD_SIGNAL}"

        # 볼린저 밴드
        bb = ta.bbands(close, length=BB_PERIOD, std=BB_STD)
        bbu_col = f"BBU_{BB_PERIOD}_{BB_STD}"
        bbm_col = f"BBM_{BB_PERIOD}_{BB_STD}"
        bbl_col = f"BBL_{BB_PERIOD}_{BB_STD}"

        # ATR
        atr = ta.atr(high, low, close, length=ATR_PERIOD)

        # 이동평균선
        ma_5 = ta.sma(close, length=5)
        ma_20 = ta.sma(close, length=20)
        ma_60 = ta.sma(close, length=60)
        ma_120 = ta.sma(close, length=120)

        # OBV
        obv = ta.obv(close, volume)

        # 현재 값 추출
        latest = df.iloc[-1]
        prev = df.iloc[-2]

        current_price = float(latest["Close"])
        prev_close = float(prev["Close"])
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

        # 볼린저 밴드 %B
        bb_upper = float(bb.iloc[-1][bbu_col])
        bb_lower = float(bb.iloc[-1][bbl_col])
        bb_middle = float(bb.iloc[-1][bbm_col])
        bb_range = bb_upper - bb_lower
        bb_pct_b = (current_price - bb_lower) / bb_range if bb_range != 0 else 0.5

        return IndicatorPacket(
            ticker=ticker,
            market=market,
            timestamp=datetime.now(),
            current_price=current_price,
            prev_close=prev_close,
            change_pct=round(
                (current_price - prev_close) / prev_close * 100, 2
            ),
            volume=int(latest["Volume"]),
            avg_volume_20d=int(volume.tail(20).mean()),
            rsi_14=float(rsi.iloc[-1]),
            macd_value=float(macd.iloc[-1][macd_col]),
            macd_signal=float(macd.iloc[-1][macds_col]),
            macd_histogram=float(macd.iloc[-1][macdh_col]),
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

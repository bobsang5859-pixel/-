"""펀더멘털 계산기. PER, PBR, ROE 등을 코드로 계산."""

import logging
from datetime import datetime

import yfinance as yf

from core.models import FundamentalPacket, MarketType
from data.collector import DataCollector

log = logging.getLogger(__name__)


class FundamentalCalculator:
    """재무 데이터 기반 펀더멘털 지표 계산."""

    def __init__(self, collector: DataCollector):
        self.collector = collector

    def calculate(
        self,
        ticker: str,
        market: MarketType,
        dart_corp_code: str = "",
    ) -> FundamentalPacket:
        """
        펀더멘털 지표를 계산한다.
        우선순위: FMP/DART API → yfinance fallback
        """
        raw = {}

        # 1차: 외부 API (FMP / DART)
        if market == MarketType.US and self.collector.fmp_api_key:
            raw = self.collector.get_fundamentals_fmp(ticker)
        elif market == MarketType.KR and self.collector.dart_api_key and dart_corp_code:
            raw = self.collector.get_fundamentals_dart(dart_corp_code)

        # 2차: yfinance fallback (API 키 없거나 실패 시)
        if not raw:
            raw = self._get_from_yfinance(ticker, market)

        market_cap = raw.pop("market_cap", None)
        if market_cap is None:
            market_cap = self.collector.get_market_cap(ticker, market)

        return FundamentalPacket(
            ticker=ticker,
            market=market,
            timestamp=datetime.now(),
            per=raw.get("per"),
            pbr=raw.get("pbr"),
            roe=raw.get("roe"),
            debt_ratio=raw.get("debt_ratio"),
            revenue_growth_yoy=raw.get("revenue_growth_yoy"),
            op_income_growth_yoy=raw.get("op_income_growth_yoy"),
            net_income_growth_yoy=raw.get("net_income_growth_yoy"),
            dividend_yield=raw.get("dividend_yield"),
            market_cap=market_cap,
        )

    def _get_from_yfinance(self, ticker: str, market: MarketType) -> dict:
        """yfinance에서 펀더멘털 데이터를 가져온다 (fallback)."""
        yf_ticker = self.collector._to_yfinance_ticker(ticker, market)
        try:
            info = yf.Ticker(yf_ticker).info
            if not info:
                return {}

            result = {
                "per": info.get("trailingPE") or info.get("forwardPE"),
                "pbr": info.get("priceToBook"),
                "roe": info.get("returnOnEquity"),
                "debt_ratio": info.get("debtToEquity"),
                "dividend_yield": info.get("dividendYield"),
                "market_cap": info.get("marketCap"),
            }

            # 성장률 계산 (yfinance에서 제공하는 경우)
            revenue_growth = info.get("revenueGrowth")
            if revenue_growth is not None:
                result["revenue_growth_yoy"] = revenue_growth

            earnings_growth = info.get("earningsGrowth")
            if earnings_growth is not None:
                result["op_income_growth_yoy"] = earnings_growth

            # debt_ratio: yfinance는 % 단위가 아닌 비율로 줌 (예: 150.0 = 150%)
            # 통일을 위해 그대로 사용
            log.info(f"yfinance 펀더멘털 수집 완료: {yf_ticker}")
            return {k: v for k, v in result.items() if v is not None}

        except Exception as e:
            log.warning(f"yfinance 펀더멘털 실패 ({yf_ticker}): {e}")
            return {}

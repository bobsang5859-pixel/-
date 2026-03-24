"""펀더멘털 계산기. PER, PBR, ROE 등을 코드로 계산."""

import logging
from datetime import datetime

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

        Args:
            ticker: 종목 코드
            market: 시장 구분
            dart_corp_code: DART 고유번호 (한국 종목만)

        Returns:
            FundamentalPacket
        """
        if market == MarketType.US:
            raw = self.collector.get_fundamentals_fmp(ticker)
        else:
            raw = self.collector.get_fundamentals_dart(dart_corp_code)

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

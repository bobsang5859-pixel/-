"""시장 해석 AI. 계산된 지표를 Claude에게 보내 매매 방향 제안을 받는다."""

import json
import logging
from pathlib import Path

from ai.claude_client import ClaudeClient
from core.models import AIProposal, FundamentalPacket, IndicatorPacket

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "market_interpret.txt"


class MarketInterpreter:
    """계산된 지표를 종합 해석하여 매매 제안을 생성한다."""

    def __init__(self, client: ClaudeClient | None = None):
        self.client = client or ClaudeClient()
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def interpret(
        self,
        indicators: IndicatorPacket,
        fundamentals: FundamentalPacket | None = None,
        portfolio_context: str = "",
    ) -> AIProposal | dict:
        """
        지표 데이터를 Claude에게 보내 매매 제안을 받는다.

        Args:
            indicators: 기술 지표 패킷
            fundamentals: 펀더멘털 패킷 (선택)
            portfolio_context: 현재 포트폴리오 상태 요약 (선택)

        Returns:
            AIProposal (성공) 또는 {"error": ...} (실패)
        """
        data_packet = self._build_data_packet(
            indicators, fundamentals, portfolio_context
        )

        log.info(f"AI 판단 요청: {indicators.ticker}")
        result = self.client.get_market_interpretation(
            system_prompt=self.system_prompt,
            data_packet=data_packet,
        )

        if isinstance(result, AIProposal):
            log.info(
                f"AI 판단 완료: {result.ticker} → {result.direction.value} "
                f"(신뢰도 {result.confidence:.2f})"
            )
        else:
            log.warning(f"AI 판단 실패: {indicators.ticker} → {result}")

        return result

    def _build_data_packet(
        self,
        indicators: IndicatorPacket,
        fundamentals: FundamentalPacket | None,
        portfolio_context: str,
    ) -> str:
        """Claude에게 보낼 데이터 패킷을 JSON 문자열로 구성한다."""
        packet = {
            "종목": indicators.ticker,
            "시장": indicators.market.value,
            "기술_지표": {
                "현재가": indicators.current_price,
                "전일대비": f"{indicators.change_pct}%",
                "거래량": indicators.volume,
                "평균거래량_20일": indicators.avg_volume_20d,
                "RSI_14": indicators.rsi_14,
                "MACD": indicators.macd_value,
                "MACD_시그널": indicators.macd_signal,
                "MACD_히스토그램": indicators.macd_histogram,
                "볼린저_상단": indicators.bb_upper,
                "볼린저_중간": indicators.bb_middle,
                "볼린저_하단": indicators.bb_lower,
                "볼린저_%B": indicators.bb_pct_b,
                "ATR_20": indicators.atr_20,
                "MA_5": indicators.ma_5,
                "MA_20": indicators.ma_20,
                "MA_60": indicators.ma_60,
                "MA_120": indicators.ma_120,
                "OBV": indicators.obv,
                "단기추세": indicators.trend_short,
                "중기추세": indicators.trend_medium,
                "골든크로스": indicators.golden_cross,
                "데드크로스": indicators.death_cross,
            },
        }

        if fundamentals:
            packet["펀더멘털"] = {
                "PER": fundamentals.per,
                "PBR": fundamentals.pbr,
                "ROE": fundamentals.roe,
                "부채비율": fundamentals.debt_ratio,
                "매출성장률_YoY": fundamentals.revenue_growth_yoy,
                "영업이익성장률_YoY": fundamentals.op_income_growth_yoy,
                "배당수익률": fundamentals.dividend_yield,
                "시가총액": fundamentals.market_cap,
            }

        if portfolio_context:
            packet["포트폴리오_상태"] = portfolio_context

        return json.dumps(packet, ensure_ascii=False, indent=2)

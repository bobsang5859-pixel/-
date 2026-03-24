"""시장 해석 AI. 계산된 지표를 LLM에게 보내 매매 방향 제안을 받는다."""

import json
import logging
import os
from pathlib import Path

from core.models import AIProposal, FundamentalPacket, IndicatorPacket

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "market_interpret.txt"


def create_ai_client():
    """AI 클라이언트 자동 선택: Ollama → Claude → Mock."""
    # 1순위: Ollama (무료, 로컬)
    try:
        import requests
        resp = requests.get("http://localhost:11434/api/tags", timeout=2)
        if resp.status_code == 200:
            from ai.ollama_client import OllamaClient
            model = os.getenv("OLLAMA_MODEL", "gemma3:12b")
            log.info(f"AI 엔진: Ollama ({model})")
            return OllamaClient(model=model)
    except Exception:
        pass

    # 2순위: Claude API (유료)
    if os.getenv("ANTHROPIC_API_KEY"):
        from ai.claude_client import ClaudeClient
        client = ClaudeClient()
        if not client.mock_mode:
            log.info("AI 엔진: Claude API")
            return client

    # 3순위: Mock (규칙 기반)
    from ai.claude_client import ClaudeClient
    log.info("AI 엔진: Mock (규칙 기반)")
    return ClaudeClient(mock=True)


class MarketInterpreter:
    """계산된 지표를 종합 해석하여 매매 제안을 생성한다."""

    def __init__(self, client=None):
        self.client = client or create_ai_client()
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def interpret(
        self,
        indicators: IndicatorPacket,
        fundamentals: FundamentalPacket | None = None,
        portfolio_context: str = "",
    ) -> AIProposal | dict:
        """지표 데이터를 LLM에게 보내 매매 제안을 받는다."""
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
        """LLM에게 보낼 데이터 패킷을 JSON 문자열로 구성한다."""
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

"""Twin Inference Pipeline. ML + RAG + LLM 통합 추론."""

import json
import logging

import requests

from core.models import AIProposal
from twin.feature_store import FeatureStore
from twin.trainer import TwinTrainer
from twin.profile import AgentProfile

log = logging.getLogger(__name__)

OLLAMA_URL = "http://localhost:11434"


class TwinInference:
    """
    LLM Twin 추론.
    ML 예측 + 유사 과거 사례 + 에이전트 성향 → LLM 종합 판단.
    """

    def __init__(self, agent_name: str = "analyst", model: str = "gemma3:12b"):
        self.agent_name = agent_name
        self.model = model
        self.store = FeatureStore()
        self.trainer = TwinTrainer()
        self.profile = AgentProfile(agent_name)

    def predict(self, indicators: dict, fundamentals: dict = None) -> AIProposal | dict:
        """
        통합 추론.

        1. ML 모델 예측
        2. 유사 과거 사례 검색
        3. 에이전트 성향 로드
        4. LLM 종합 판단
        5. 경험 저장
        """
        ticker = indicators.get("ticker", "UNKNOWN")

        # 1. ML 예측
        ml_result = self.trainer.predict(indicators)

        # 2. 유사 과거 사례
        similar = self.store.get_similar_experiences(indicators, top_k=5)

        # 3. 에이전트 성향
        profile_ctx = self.profile.to_prompt_context()

        # 4. LLM 종합 판단
        prompt = self._build_prompt(ticker, indicators, fundamentals, ml_result, similar, profile_ctx)
        response = self._call_llm(prompt)

        if not response:
            return {"error": "LLM_FAILED"}

        # JSON 파싱
        proposal = self._parse_response(response, ticker)

        # 5. 경험 저장
        if isinstance(proposal, AIProposal):
            self.store.save_experience(
                ticker=ticker,
                indicators=indicators,
                decision=proposal.direction.value,
                confidence=proposal.confidence,
                agent_name=self.agent_name,
            )

        return proposal

    def _build_prompt(
        self, ticker, indicators, fundamentals, ml_result, similar, profile_ctx
    ) -> str:
        sections = []

        sections.append(f"종목: {ticker}")

        # 현재 지표
        sections.append(f"""
현재 기술 지표:
- RSI(14): {indicators.get('rsi_14', 'N/A')}
- MACD 히스토그램: {indicators.get('macd_histogram', 'N/A')}
- 볼린저 %B: {indicators.get('bb_pct_b', 'N/A')}
- 단기추세: {indicators.get('trend_short', 'N/A')}
- 중기추세: {indicators.get('trend_medium', 'N/A')}""")

        if fundamentals:
            sections.append(f"""
펀더멘털:
- PER: {fundamentals.get('per', 'N/A')}
- ROE: {fundamentals.get('roe', 'N/A')}""")

        # ML 예측
        if ml_result.get("status") != "NO_MODEL":
            sections.append(f"""
ML 모델 예측:
- 방향: {ml_result.get('prediction', 'N/A')}
- 확률: BUY {ml_result.get('probabilities', {}).get('BUY', 0):.0%} / HOLD {ml_result.get('probabilities', {}).get('HOLD', 0):.0%} / SELL {ml_result.get('probabilities', {}).get('SELL', 0):.0%}
- 신뢰도: {ml_result.get('confidence', 0):.0%}""")

        # 유사 과거 사례
        if similar:
            cases = "\n".join(
                f"  - {s['ticker']} ({s['date'][:10]}): {s['decision']} → {s['outcome_5d']} ({'정답' if s['was_correct'] else '오답'})"
                for s in similar[:3]
            )
            sections.append(f"""
유사한 과거 사례:
{cases}""")

        # 에이전트 성향
        if profile_ctx:
            sections.append(f"\n에이전트 성향:\n{profile_ctx}")

        data_block = "\n".join(sections)

        return f"""당신은 투자 전략가입니다. 아래 데이터를 종합하여 매매 판단을 내리세요.

{data_block}

반드시 아래 JSON 형식으로만 답하세요:
{{"ticker": "{ticker}", "direction": "BUY 또는 SELL 또는 HOLD", "reasoning": "판단 근거", "confidence": 0.0~1.0, "target_return_pct": 0.01~0.05, "stop_loss_pct": 0.01~0.05, "time_horizon": "short 또는 medium", "catalysts": ["촉매"], "risks": ["리스크"]}}"""

    def _call_llm(self, prompt: str) -> str:
        try:
            resp = requests.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.3, "num_predict": 1500},
                },
                timeout=120,
            )
            resp.raise_for_status()
            return resp.json().get("message", {}).get("content", "")
        except Exception as e:
            log.error(f"[TwinInference] LLM 호출 실패: {e}")
            return ""

    def _parse_response(self, text: str, ticker: str) -> AIProposal | dict:
        """LLM 응답에서 AIProposal 파싱."""
        cleaned = text.strip()

        # ```json ``` 제거
        if "```" in cleaned:
            lines = cleaned.split("\n")
            json_lines = []
            inside = False
            for line in lines:
                if line.strip().startswith("```") and not inside:
                    inside = True
                    continue
                elif line.strip() == "```" and inside:
                    break
                elif inside:
                    json_lines.append(line)
            if json_lines:
                cleaned = "\n".join(json_lines)

        # JSON 추출
        start = cleaned.find("{")
        end = cleaned.rfind("}") + 1
        if start == -1 or end <= start:
            return {"error": "JSON_NOT_FOUND", "raw": text[:200]}

        try:
            data = json.loads(cleaned[start:end])
            return AIProposal(**data)
        except Exception as e:
            return {"error": "PARSE_FAILED", "detail": str(e), "raw": text[:200]}

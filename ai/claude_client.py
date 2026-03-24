"""Claude API 안전 래퍼. 모든 호출에 retry + timeout + JSON 파싱."""

import json
import logging
import os
import time

from pydantic import ValidationError

from core.constants import CLAUDE_MAX_RETRIES, CLAUDE_MAX_TOKENS, CLAUDE_MODEL, CLAUDE_TIMEOUT
from core.models import AIProposal

log = logging.getLogger(__name__)


class ClaudeClient:
    """
    Claude API 안전 래퍼.
    - API 키가 없으면 자동으로 mock 모드
    - 모든 호출에 retry + timeout
    - JSON 파싱 실패 시 graceful fallback
    - 응답을 Pydantic 모델로 검증
    """

    def __init__(
        self,
        max_retries: int = CLAUDE_MAX_RETRIES,
        timeout: float = CLAUDE_TIMEOUT,
        model: str = CLAUDE_MODEL,
        mock: bool = False,
    ):
        self.max_retries = max_retries
        self.timeout = timeout
        self.model = model

        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        if mock or not api_key:
            self.client = None
            self.mock_mode = True
            if not mock:
                log.warning("ANTHROPIC_API_KEY 미설정. Mock 모드로 동작합니다.")
        else:
            from anthropic import Anthropic
            self.client = Anthropic()
            self.mock_mode = False

    def get_market_interpretation(
        self,
        system_prompt: str,
        data_packet: str,
    ) -> AIProposal | dict:
        """
        시장 해석 요청.

        Returns:
            AIProposal (성공) 또는 {"error": ...} (실패)
        """
        if self.mock_mode:
            return self._mock_interpretation(data_packet)

        raw = self._call_api(
            system=system_prompt,
            user_message=data_packet,
        )

        if isinstance(raw, dict) and "error" in raw:
            return raw

        try:
            proposal = AIProposal(**raw)
            return proposal
        except ValidationError as e:
            log.error(f"AI 응답 스키마 검증 실패: {e}")
            return {"error": "SCHEMA_VALIDATION_FAILED", "detail": str(e), "raw": raw}

    def _mock_interpretation(self, data_packet: str) -> AIProposal | dict:
        """
        Mock 모드: 지표 데이터를 규칙 기반으로 해석.
        Claude 없이도 파이프라인 테스트 가능.
        """
        try:
            data = json.loads(data_packet)
        except json.JSONDecodeError:
            return {"error": "MOCK_PARSE_FAILED", "detail": "data_packet JSON 파싱 실패"}

        tech = data.get("기술_지표", {})
        ticker = data.get("종목", "UNKNOWN")
        rsi = tech.get("RSI_14", 50)
        macd_hist = tech.get("MACD_히스토그램", 0)
        trend = tech.get("단기추세", "sideways")
        bb_pctb = tech.get("볼린저_%B", 0.5)

        # 간단한 규칙 기반 판단
        score = 0
        reasons = []
        catalysts = []
        risks = []

        if rsi < 30:
            score += 2
            reasons.append(f"RSI {rsi:.1f} 과매도 구간")
            catalysts.append("RSI 과매도 반등 가능")
        elif rsi < 40:
            score += 1
            reasons.append(f"RSI {rsi:.1f} 저평가 구간")
        elif rsi > 70:
            score -= 2
            reasons.append(f"RSI {rsi:.1f} 과매수 구간")
            risks.append("RSI 과매수 조정 가능")
        elif rsi > 60:
            score -= 1
            reasons.append(f"RSI {rsi:.1f} 고평가 구간")

        if macd_hist > 0:
            score += 1
            catalysts.append("MACD 양전환")
        elif macd_hist < 0:
            score -= 1
            risks.append("MACD 음전환")

        if trend == "up":
            score += 1
        elif trend == "down":
            score -= 1
            risks.append("하락 추세 지속")

        if bb_pctb < 0.2:
            score += 1
            catalysts.append("볼린저 밴드 하단 근접")
        elif bb_pctb > 0.8:
            score -= 1
            risks.append("볼린저 밴드 상단 근접")

        if score >= 1:
            direction = "BUY"
            confidence = min(0.65 + score * 0.05, 0.85)
        elif score <= -1:
            direction = "SELL"
            confidence = min(0.65 + abs(score) * 0.05, 0.85)
        else:
            direction = "HOLD"
            confidence = 0.50

        reasoning = f"[Mock] {'; '.join(reasons)}" if reasons else "[Mock] 중립적 지표"

        try:
            return AIProposal(
                ticker=ticker,
                direction=direction,
                reasoning=reasoning,
                confidence=round(confidence, 3),
                target_return_pct=0.03 if direction == "BUY" else 0.02,
                stop_loss_pct=0.02,
                time_horizon="medium",
                catalysts=catalysts,
                risks=risks,
            )
        except Exception as e:
            return {"error": "MOCK_PROPOSAL_FAILED", "detail": str(e)}

    def _call_api(self, system: str, user_message: str) -> dict:
        """내부 API 호출 + 재시도 로직."""
        from anthropic import APIError, APITimeoutError, RateLimitError

        last_error = None

        for attempt in range(self.max_retries):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=CLAUDE_MAX_TOKENS,
                    system=system,
                    messages=[{"role": "user", "content": user_message}],
                    timeout=self.timeout,
                )

                text = response.content[0].text
                return self._parse_json(text)

            except RateLimitError as e:
                wait = min(2**attempt * 5, 60)
                log.warning(
                    f"Rate limit (시도 {attempt + 1}/{self.max_retries}). {wait}초 대기"
                )
                time.sleep(wait)
                last_error = e

            except APITimeoutError as e:
                log.warning(f"API 타임아웃 (시도 {attempt + 1}/{self.max_retries})")
                last_error = e
                time.sleep(2)

            except APIError as e:
                log.error(f"API 에러 (시도 {attempt + 1}): {e}")
                last_error = e
                if attempt < self.max_retries - 1:
                    time.sleep(2**attempt)

            except json.JSONDecodeError as e:
                log.error(f"JSON 파싱 실패 (시도 {attempt + 1}): {e}")
                last_error = e
                if attempt < self.max_retries - 1:
                    time.sleep(1)

            except Exception as e:
                log.error(f"예상치 못한 에러: {type(e).__name__}: {e}")
                return {"error": "UNEXPECTED", "detail": str(e)}

        return {"error": "MAX_RETRIES_EXCEEDED", "last_error": str(last_error)}

    def _parse_json(self, text: str) -> dict:
        """Claude 응답에서 JSON 추출."""
        cleaned = text.strip()

        # ```json ... ``` 형식 처리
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

        # 직접 파싱 시도
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # { } 블록만 추출
        start = cleaned.find("{")
        end = cleaned.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end])
            except json.JSONDecodeError:
                pass

        raise json.JSONDecodeError(
            f"JSON 추출 실패. 원본 앞 200자: {text[:200]}", text, 0
        )

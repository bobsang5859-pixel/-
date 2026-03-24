"""Claude API 안전 래퍼. 모든 호출에 retry + timeout + JSON 파싱."""

import json
import logging
import time

from anthropic import Anthropic, APIError, APITimeoutError, RateLimitError
from pydantic import ValidationError

from core.constants import CLAUDE_MAX_RETRIES, CLAUDE_MAX_TOKENS, CLAUDE_MODEL, CLAUDE_TIMEOUT
from core.exceptions import AIResponseParsingError, AISchemaValidationError, AIServiceError
from core.models import AIProposal

log = logging.getLogger(__name__)


class ClaudeClient:
    """
    Claude API 안전 래퍼.
    - 모든 호출에 retry + timeout
    - JSON 파싱 실패 시 graceful fallback
    - 응답을 Pydantic 모델로 검증
    """

    def __init__(
        self,
        max_retries: int = CLAUDE_MAX_RETRIES,
        timeout: float = CLAUDE_TIMEOUT,
        model: str = CLAUDE_MODEL,
    ):
        self.client = Anthropic()
        self.max_retries = max_retries
        self.timeout = timeout
        self.model = model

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

    def _call_api(self, system: str, user_message: str) -> dict:
        """내부 API 호출 + 재시도 로직."""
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

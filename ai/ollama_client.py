"""Ollama API 클라이언트. 로컬 LLM으로 시장 해석."""

import json
import logging
import time

import requests
from pydantic import ValidationError

from core.models import AIProposal

log = logging.getLogger(__name__)

OLLAMA_URL = "http://localhost:11434"


class OllamaClient:
    """
    Ollama 로컬 LLM 클라이언트.
    - 무료, 인터넷 불필요
    - Claude와 동일한 인터페이스 (get_market_interpretation)
    """

    def __init__(self, model: str = "gemma3:12b", timeout: float = 120.0):
        self.model = model
        self.timeout = timeout

    def get_market_interpretation(
        self,
        system_prompt: str,
        data_packet: str,
    ) -> AIProposal | dict:
        """시장 해석 요청. Claude 클라이언트와 동일한 인터페이스."""
        raw = self._call_api(system=system_prompt, user_message=data_packet)

        if isinstance(raw, dict) and "error" in raw:
            return raw

        try:
            proposal = AIProposal(**raw)
            return proposal
        except ValidationError as e:
            log.error(f"Ollama 응답 스키마 검증 실패: {e}")
            return {"error": "SCHEMA_VALIDATION_FAILED", "detail": str(e), "raw": raw}

    def _call_api(self, system: str, user_message: str) -> dict:
        """Ollama API 호출."""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
            "options": {
                "temperature": 0.3,
                "num_predict": 2000,
            },
        }

        try:
            resp = requests.post(
                f"{OLLAMA_URL}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data.get("message", {}).get("content", "")

            if not text:
                return {"error": "EMPTY_RESPONSE"}

            return self._parse_json(text)

        except requests.ConnectionError:
            log.error("Ollama 연결 실패. ollama serve 실행 중인지 확인하세요.")
            return {"error": "CONNECTION_FAILED", "detail": "Ollama 서버에 연결할 수 없습니다"}
        except requests.Timeout:
            log.error(f"Ollama 타임아웃 ({self.timeout}초)")
            return {"error": "TIMEOUT"}
        except json.JSONDecodeError as e:
            log.error(f"Ollama JSON 파싱 실패: {e}")
            return {"error": "JSON_PARSE_FAILED", "detail": str(e)}
        except Exception as e:
            log.error(f"Ollama 에러: {type(e).__name__}: {e}")
            return {"error": "UNEXPECTED", "detail": str(e)}

    def _parse_json(self, text: str) -> dict:
        """LLM 응답에서 JSON 추출."""
        cleaned = text.strip()

        # ```json ... ``` 형식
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

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # { } 블록 추출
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

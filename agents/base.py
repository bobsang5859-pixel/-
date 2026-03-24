"""에이전트 기반 프레임워크. 각 에이전트는 LLM + 도구 + 메모리를 가진다."""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import requests

log = logging.getLogger(__name__)

OLLAMA_URL = "http://localhost:11434"


@dataclass
class Tool:
    """에이전트가 사용할 수 있는 도구."""
    name: str
    description: str
    parameters: dict  # JSON Schema
    function: Callable  # 실제 실행 함수

    def to_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


class BaseAgent:
    """
    에이전트 기본 클래스.
    - LLM (Ollama)으로 사고
    - 도구(Tool)로 행동
    - 메모리로 기억
    - 반복 추론 (ReAct 패턴)
    """

    def __init__(
        self,
        name: str,
        role: str,
        model: str = "gemma3:12b",
        tools: list[Tool] | None = None,
        max_iterations: int = 5,
    ):
        self.name = name
        self.role = role
        self.model = model
        self.tools = tools or []
        self.max_iterations = max_iterations
        self.memory: list[dict] = []

    def run(self, task: str) -> str:
        """
        태스크를 받아 자율적으로 실행.
        ReAct 루프: 생각 → 도구 호출 → 관찰 → 반복 → 최종 답변
        """
        system_prompt = self._build_system_prompt()
        self.memory.append({"role": "user", "content": task})

        for i in range(self.max_iterations):
            response = self._call_llm(system_prompt)

            if not response:
                return "[에이전트 응답 없음]"

            # 도구 호출 파싱
            tool_call = self._parse_tool_call(response)

            if tool_call:
                tool_name = tool_call["tool"]
                tool_args = tool_call.get("args", {})

                # 도구 실행
                result = self._execute_tool(tool_name, tool_args)
                observation = f"[도구 결과: {tool_name}]\n{result}"

                self.memory.append({"role": "assistant", "content": response})
                self.memory.append({"role": "user", "content": observation})
                log.info(f"[{self.name}] 도구 호출: {tool_name} → 결과 수신")

            else:
                # 도구 호출 없음 = 최종 답변
                self.memory.append({"role": "assistant", "content": response})
                log.info(f"[{self.name}] 최종 답변 (반복 {i+1}회)")
                return response

        return self.memory[-1].get("content", "[최대 반복 초과]")

    def chat(self, message: str) -> str:
        """단순 대화 (도구 호출 없이)."""
        self.memory.append({"role": "user", "content": message})
        system_prompt = f"당신은 {self.name}입니다. {self.role}\n한국어로 친근하게 답하세요."

        response = self._call_llm(system_prompt)
        if response:
            self.memory.append({"role": "assistant", "content": response})
        return response or "[응답 없음]"

    def _build_system_prompt(self) -> str:
        tools_desc = ""
        if self.tools:
            tools_list = "\n".join(
                f"- {t.name}: {t.description}" for t in self.tools
            )
            tools_desc = f"""

사용 가능한 도구:
{tools_list}

도구를 사용하려면 반드시 아래 JSON 형식으로 응답하세요:
```json
{{"tool": "도구이름", "args": {{"param1": "value1"}}}}
```

도구가 필요 없으면 그냥 자연어로 최종 답변하세요.
한 번에 하나의 도구만 호출하세요."""

        return f"""당신은 '{self.name}'입니다.
역할: {self.role}
{tools_desc}

생각의 과정을 보여주세요:
1. 먼저 무엇을 해야 하는지 생각
2. 필요하면 도구 호출
3. 결과를 보고 판단
4. 충분하면 최종 답변"""

    def _call_llm(self, system_prompt: str) -> str:
        """Ollama LLM 호출."""
        messages = [{"role": "system", "content": system_prompt}]
        # 최근 메모리만 (컨텍스트 제한)
        messages.extend(self.memory[-10:])

        try:
            resp = requests.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "options": {"temperature": 0.3, "num_predict": 1500},
                },
                timeout=120,
            )
            resp.raise_for_status()
            return resp.json().get("message", {}).get("content", "")
        except requests.ConnectionError:
            return "[Ollama 서버 연결 실패]"
        except Exception as e:
            log.error(f"[{self.name}] LLM 호출 실패: {e}")
            return f"[LLM 에러: {e}]"

    def _parse_tool_call(self, response: str) -> dict | None:
        """응답에서 도구 호출 JSON 추출."""
        # ```json { "tool": ... } ``` 형식
        text = response
        if "```" in text:
            lines = text.split("\n")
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
                text = "\n".join(json_lines)

        # JSON 추출
        start = text.find("{")
        end = text.rfind("}") + 1
        if start != -1 and end > start:
            try:
                data = json.loads(text[start:end])
                if "tool" in data:
                    return data
            except json.JSONDecodeError:
                pass

        return None

    def _execute_tool(self, tool_name: str, args: dict) -> str:
        """도구 실행."""
        for tool in self.tools:
            if tool.name == tool_name:
                try:
                    result = tool.function(**args)
                    if isinstance(result, (dict, list)):
                        return json.dumps(result, ensure_ascii=False, default=str)[:3000]
                    return str(result)[:3000]
                except Exception as e:
                    return f"[도구 실행 실패: {e}]"
        return f"[알 수 없는 도구: {tool_name}]"

    def clear_memory(self):
        """메모리 초기화."""
        self.memory.clear()

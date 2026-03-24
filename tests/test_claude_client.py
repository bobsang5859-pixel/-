"""Claude 래퍼 JSON 파싱 테스트. API 호출 없이 파싱 로직만 테스트."""

import json

import pytest

from ai.claude_client import ClaudeClient


class TestJsonParsing:
    """JSON 파싱 로직 테스트."""

    def setup_method(self):
        # API 호출 없이 파싱만 테스트하므로 클라이언트는 초기화하지 않음
        self.client = ClaudeClient.__new__(ClaudeClient)

    def test_plain_json(self):
        text = '{"ticker": "AAPL", "direction": "BUY"}'
        result = self.client._parse_json(text)
        assert result["ticker"] == "AAPL"
        assert result["direction"] == "BUY"

    def test_json_with_code_fences(self):
        text = '```json\n{"ticker": "AAPL", "direction": "SELL"}\n```'
        result = self.client._parse_json(text)
        assert result["ticker"] == "AAPL"
        assert result["direction"] == "SELL"

    def test_json_with_surrounding_text(self):
        text = 'Here is my analysis:\n{"ticker": "NVDA", "confidence": 0.85}\nThat is my recommendation.'
        result = self.client._parse_json(text)
        assert result["ticker"] == "NVDA"
        assert result["confidence"] == 0.85

    def test_json_with_code_fences_and_language(self):
        text = '```json\n{\n  "ticker": "MSFT",\n  "direction": "HOLD"\n}\n```'
        result = self.client._parse_json(text)
        assert result["ticker"] == "MSFT"

    def test_invalid_json_raises(self):
        text = "This is not JSON at all"
        with pytest.raises(json.JSONDecodeError):
            self.client._parse_json(text)

    def test_nested_json(self):
        text = '{"ticker": "AAPL", "catalysts": ["good earnings", "new product"]}'
        result = self.client._parse_json(text)
        assert len(result["catalysts"]) == 2

    def test_json_with_whitespace(self):
        text = '\n\n  {"ticker": "GOOGL"}  \n\n'
        result = self.client._parse_json(text)
        assert result["ticker"] == "GOOGL"

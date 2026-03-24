"""분석 에이전트. 시장 해석 + 매매 판단을 자율 수행."""

import json
import os
import logging

from agents.base import BaseAgent, Tool

log = logging.getLogger(__name__)


def tool_interpret_data(data_json: str) -> dict:
    """기술 지표와 펀더멘털 데이터를 종합 해석한다. (LLM 자체가 해석)"""
    # 이 도구는 데이터를 그대로 반환 — LLM이 해석
    try:
        return json.loads(data_json)
    except Exception:
        return {"raw": data_json}


def tool_check_market_sentiment() -> dict:
    """시장 전반 분위기를 확인한다 (VIX, 주요 지수)."""
    os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")
    try:
        import yfinance as yf
        vix = yf.download("^VIX", period="5d", progress=False, auto_adjust=True)
        spy = yf.download("SPY", period="5d", progress=False, auto_adjust=True)

        vix_close = vix["Close"].squeeze()
        spy_close = spy["Close"].squeeze()

        return {
            "VIX": round(float(vix_close.iloc[-1]), 2),
            "VIX_변화": round(float(vix_close.iloc[-1] - vix_close.iloc[-2]), 2),
            "SPY": round(float(spy_close.iloc[-1]), 2),
            "SPY_변화율": round(
                (float(spy_close.iloc[-1]) - float(spy_close.iloc[-2]))
                / float(spy_close.iloc[-2]) * 100, 2
            ),
        }
    except Exception as e:
        return {"error": str(e)}


def tool_compare_peers(ticker: str) -> dict:
    """동종 업계 종목과 비교한다."""
    os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")
    peers_map = {
        "AAPL": ["MSFT", "GOOGL"],
        "MSFT": ["AAPL", "GOOGL"],
        "NVDA": ["AMD", "INTC"],
        "AMZN": ["GOOGL", "MSFT"],
        "GOOGL": ["MSFT", "AAPL"],
        "JPM": ["BAC", "GS"],
    }
    peers = peers_map.get(ticker, [])
    if not peers:
        return {"message": f"{ticker}의 비교 대상 없음"}

    try:
        import yfinance as yf
        result = {}
        for p in [ticker] + peers:
            d = yf.download(p, period="1mo", progress=False, auto_adjust=True)
            close = d["Close"].squeeze()
            if len(close) >= 2:
                ret = (float(close.iloc[-1]) - float(close.iloc[0])) / float(close.iloc[0]) * 100
                result[p] = round(ret, 2)
        return {"1개월_수익률_비교": result}
    except Exception as e:
        return {"error": str(e)}


TOOLS = [
    Tool(
        name="check_market_sentiment",
        description="시장 전반 분위기를 확인한다 (VIX 공포지수, SPY 등락)",
        parameters={},
        function=tool_check_market_sentiment,
    ),
    Tool(
        name="compare_peers",
        description="동종 업계 종목의 최근 1개월 수익률을 비교한다",
        parameters={"ticker": "종목코드"},
        function=tool_compare_peers,
    ),
]


def create_analyst_agent() -> BaseAgent:
    return BaseAgent(
        name="분석 에이전트",
        role="시니어 투자 전략가. 기술 지표와 펀더멘털을 종합 해석하여 BUY/SELL/HOLD 판단을 내립니다. 시장 분위기와 동종 업계 비교를 통해 확신도를 높입니다.",
        tools=TOOLS,
        max_iterations=5,
    )

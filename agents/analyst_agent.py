"""분석 에이전트. Twin 추론 + 시장 해석 + 매매 판단을 자율 수행."""

import json
import os
import logging

from agents.base import BaseAgent, Tool

os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")
log = logging.getLogger(__name__)


def tool_twin_analyze(ticker: str, market: str = "US") -> dict:
    """LLM Twin으로 종목을 분석한다 (ML예측 + 유사사례 + LLM판단)."""
    from data.collector import DataCollector
    from data.indicators import TechnicalEngine
    from data.fundamentals import FundamentalCalculator
    from core.models import MarketType
    from twin.inference import TwinInference

    mkt = MarketType.KR if market == "KR" else MarketType.US
    collector = DataCollector()
    engine = TechnicalEngine()
    fund_calc = FundamentalCalculator(collector)

    df = collector.get_price_history(ticker, mkt, days=200)
    indicators = engine.calculate(ticker, mkt, df)

    fund = {}
    try:
        f_packet = fund_calc.calculate(ticker, mkt)
        fund = {"per": f_packet.per, "roe": f_packet.roe}
    except Exception:
        pass

    ind_dict = {
        "ticker": ticker, "current_price": indicators.current_price,
        "rsi_14": indicators.rsi_14, "macd_value": indicators.macd_value,
        "macd_histogram": indicators.macd_histogram, "bb_pct_b": indicators.bb_pct_b,
        "atr_20": indicators.atr_20, "trend_short": indicators.trend_short,
        "trend_medium": indicators.trend_medium,
        "golden_cross": indicators.golden_cross, "death_cross": indicators.death_cross,
        "volume": indicators.volume, "avg_volume_20d": indicators.avg_volume_20d,
        "ma_cross": "golden" if indicators.golden_cross else ("death" if indicators.death_cross else "none"),
        "volume_ratio": round(indicators.volume / max(indicators.avg_volume_20d, 1), 2),
        **fund,
    }

    twin = TwinInference(agent_name="analyst")
    result = twin.predict(ind_dict, fund)

    from core.models import AIProposal
    if isinstance(result, AIProposal):
        return {
            "ticker": ticker, "direction": result.direction.value,
            "confidence": result.confidence, "reasoning": result.reasoning,
            "target": f"{result.target_return_pct:.1%}",
            "stop_loss": f"{result.stop_loss_pct:.1%}",
            "catalysts": result.catalysts, "risks": result.risks,
        }
    return result


def tool_check_market_sentiment() -> dict:
    """시장 전반 분위기를 확인한다 (VIX, SPY, 시장 레짐)."""
    from twin.data_pipeline import RegimeDetector
    return RegimeDetector().detect()


def tool_compare_peers(ticker: str) -> dict:
    """동종 업계 종목과 비교한다."""
    import yfinance as yf
    peers_map = {
        "AAPL": ["MSFT", "GOOGL"], "MSFT": ["AAPL", "GOOGL"],
        "NVDA": ["AMD", "INTC"], "AMZN": ["GOOGL", "MSFT"],
        "GOOGL": ["MSFT", "AAPL"], "JPM": ["BAC", "GS"],
    }
    peers = peers_map.get(ticker, [])
    if not peers:
        return {"message": f"{ticker}의 비교 대상 없음"}
    try:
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


def tool_get_news_sentiment(ticker: str) -> dict:
    """종목의 뉴스 감성을 분석한다."""
    from twin.data_pipeline import NewsCollector
    return NewsCollector().collect_and_analyze(ticker)


def tool_get_similar_cases(ticker: str, market: str = "US") -> list:
    """현재와 유사한 과거 판단 사례를 검색한다."""
    from data.collector import DataCollector
    from data.indicators import TechnicalEngine
    from core.models import MarketType
    from twin.feature_store import FeatureStore

    mkt = MarketType.KR if market == "KR" else MarketType.US
    collector = DataCollector()
    engine = TechnicalEngine()
    df = collector.get_price_history(ticker, mkt, days=200)
    indicators = engine.calculate(ticker, mkt, df)

    store = FeatureStore()
    return store.get_similar_experiences({
        "rsi_14": indicators.rsi_14,
        "macd_histogram": indicators.macd_histogram,
        "bb_pct_b": indicators.bb_pct_b,
    }, top_k=5)


TOOLS = [
    Tool(
        name="twin_analyze",
        description="LLM Twin으로 종목을 분석한다 (ML예측 + 유사사례 + AI판단 통합)",
        parameters={"ticker": "종목코드", "market": "US 또는 KR"},
        function=tool_twin_analyze,
    ),
    Tool(
        name="check_market_sentiment",
        description="시장 전반 분위기를 확인한다 (VIX, SPY, 시장 레짐)",
        parameters={},
        function=tool_check_market_sentiment,
    ),
    Tool(
        name="compare_peers",
        description="동종 업계 종목의 최근 1개월 수익률을 비교한다",
        parameters={"ticker": "종목코드"},
        function=tool_compare_peers,
    ),
    Tool(
        name="get_news_sentiment",
        description="종목의 최근 뉴스 헤드라인과 감성을 분석한다",
        parameters={"ticker": "종목코드"},
        function=tool_get_news_sentiment,
    ),
    Tool(
        name="get_similar_cases",
        description="현재와 유사한 과거 판단 사례를 검색한다",
        parameters={"ticker": "종목코드", "market": "US 또는 KR"},
        function=tool_get_similar_cases,
    ),
]


def create_analyst_agent() -> BaseAgent:
    return BaseAgent(
        name="분석 에이전트",
        role="시니어 투자 전략가. LLM Twin 시스템을 활용하여 ML예측, 유사 과거 사례, 뉴스 감성, 시장 레짐을 종합하여 BUY/SELL/HOLD 판단을 내립니다.",
        tools=TOOLS,
        max_iterations=5,
    )

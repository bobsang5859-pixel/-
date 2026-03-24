"""리포트 에이전트. 성과 분석 + 알림 생성을 자율 수행."""

import logging

from agents.base import BaseAgent, Tool

log = logging.getLogger(__name__)


def tool_get_recent_trades() -> list:
    """최근 거래 내역을 조회한다."""
    from storage.database import Database
    from storage.models_db import TradeRecord
    db = Database()
    session = db.get_session()
    trades = session.query(TradeRecord).order_by(TradeRecord.executed_at.desc()).limit(10).all()
    result = []
    for t in trades:
        result.append({
            "ticker": t.ticker, "direction": t.direction,
            "quantity": t.quantity, "price": t.filled_price,
            "status": t.status, "date": str(t.executed_at),
        })
    session.close()
    return result


def tool_get_recent_proposals() -> list:
    """최근 AI 제안 내역을 조회한다."""
    from storage.database import Database
    from storage.models_db import AIProposalRecord
    db = Database()
    session = db.get_session()
    proposals = session.query(AIProposalRecord).order_by(AIProposalRecord.created_at.desc()).limit(10).all()
    result = []
    for p in proposals:
        result.append({
            "ticker": p.ticker, "direction": p.direction,
            "confidence": p.confidence, "reasoning": p.reasoning[:100] if p.reasoning else "",
            "date": str(p.created_at),
        })
    session.close()
    return result


def tool_get_portfolio_snapshot() -> dict:
    """현재 포트폴리오 스냅샷을 조회한다."""
    from storage.database import Database
    from storage.models_db import DailySnapshot
    db = Database()
    session = db.get_session()
    snap = session.query(DailySnapshot).order_by(DailySnapshot.date.desc()).first()
    session.close()
    if snap:
        return {
            "date": snap.date, "total_value": snap.total_value,
            "cash": snap.cash, "invested": snap.invested,
            "num_positions": snap.num_positions,
        }
    return {"message": "스냅샷 없음"}


TOOLS = [
    Tool(
        name="get_recent_trades",
        description="최근 거래 내역(10건)을 조회한다",
        parameters={},
        function=tool_get_recent_trades,
    ),
    Tool(
        name="get_recent_proposals",
        description="최근 AI 제안 내역(10건)을 조회한다",
        parameters={},
        function=tool_get_recent_proposals,
    ),
    Tool(
        name="get_portfolio_snapshot",
        description="현재 포트폴리오 스냅샷(총자산, 현금, 포지션수)을 조회한다",
        parameters={},
        function=tool_get_portfolio_snapshot,
    ),
]


def create_report_agent() -> BaseAgent:
    return BaseAgent(
        name="리포트 에이전트",
        role="투자 성과 분석가. 거래 내역, AI 제안, 포트폴리오 상태를 분석하여 읽기 쉬운 리포트를 작성합니다.",
        tools=TOOLS,
        max_iterations=3,
    )

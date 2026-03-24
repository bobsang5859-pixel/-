"""자주 쓰는 DB 쿼리."""

import json
import logging
from datetime import datetime

from sqlalchemy.orm import Session

from storage.models_db import (
    AIProposalRecord,
    AuditLog,
    DailySnapshot,
    PositionRecord,
    RiskCheckRecord,
    TradeRecord,
)

log = logging.getLogger(__name__)


def save_ai_proposal(session: Session, proposal) -> None:
    """AI 제안을 DB에 저장."""
    record = AIProposalRecord(
        id=proposal.id,
        ticker=proposal.ticker,
        direction=proposal.direction.value,
        reasoning=proposal.reasoning,
        confidence=proposal.confidence,
        target_return_pct=proposal.target_return_pct,
        stop_loss_pct=proposal.stop_loss_pct,
        time_horizon=proposal.time_horizon,
        catalysts=json.dumps(proposal.catalysts, ensure_ascii=False),
        risks=json.dumps(proposal.risks, ensure_ascii=False),
        created_at=proposal.created_at,
    )
    session.add(record)
    session.commit()


def save_risk_check(session: Session, result) -> None:
    """리스크 검증 결과를 DB에 저장."""
    record = RiskCheckRecord(
        id=result.id,
        proposal_id=result.proposal.id,
        status=result.status,
        failures=json.dumps(result.failures, ensure_ascii=False),
        warnings=json.dumps(result.warnings, ensure_ascii=False),
        max_loss_amount=result.max_loss_amount,
        max_loss_pct=result.max_loss_pct,
        position_concentration=result.position_concentration,
        cash_after_trade=result.cash_after_trade,
        checked_at=result.checked_at,
    )
    session.add(record)
    session.commit()


def get_open_positions(session: Session) -> list[PositionRecord]:
    """열린 포지션 목록 조회."""
    return (
        session.query(PositionRecord)
        .filter(PositionRecord.closed_at.is_(None))
        .all()
    )


def get_today_trades(session: Session) -> list[TradeRecord]:
    """오늘 거래 내역 조회."""
    today = datetime.now().strftime("%Y-%m-%d")
    return (
        session.query(TradeRecord)
        .filter(TradeRecord.ordered_at >= today)
        .all()
    )


def add_audit_log(session: Session, event_type: str, detail: dict) -> None:
    """감사 로그 추가."""
    record = AuditLog(
        event_type=event_type,
        detail=json.dumps(detail, ensure_ascii=False, default=str),
    )
    session.add(record)
    session.commit()


def get_latest_snapshot(session: Session) -> DailySnapshot | None:
    """가장 최근 일일 스냅샷 조회."""
    return (
        session.query(DailySnapshot)
        .order_by(DailySnapshot.date.desc())
        .first()
    )

"""Streamlit 대시보드 MVP."""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

import streamlit as st

from risk.kill_switch import KillSwitch
from storage.database import Database
from storage.models_db import (
    AIProposalRecord,
    AuditLog,
    DailySnapshot,
    PositionRecord,
    RiskCheckRecord,
    TradeRecord,
)

st.set_page_config(page_title="AI 투자 시스템", page_icon="📊", layout="wide")


@st.cache_resource
def get_db():
    db = Database()
    db.create_tables()
    return db


def main():
    st.title("📊 AI 투자 시스템 대시보드")

    # 사이드바
    page = st.sidebar.radio("메뉴", ["개요", "AI 제안", "거래 내역", "설정"])

    db = get_db()
    session = db.get_session()

    if page == "개요":
        render_overview(session)
    elif page == "AI 제안":
        render_proposals(session)
    elif page == "거래 내역":
        render_trades(session)
    elif page == "설정":
        render_settings()

    session.close()


def render_overview(session):
    """포지션 현황 & 요약."""
    st.header("포지션 현황")

    # 열린 포지션
    positions = (
        session.query(PositionRecord)
        .filter(PositionRecord.closed_at.is_(None))
        .all()
    )

    if positions:
        col1, col2, col3 = st.columns(3)
        total_invested = sum(p.quantity * (p.current_price or p.avg_entry_price) for p in positions)
        col1.metric("보유 종목", f"{len(positions)}개")
        col2.metric("투자 금액", f"₩{total_invested:,.0f}")

        unrealized = sum(
            p.quantity * ((p.current_price or p.avg_entry_price) - p.avg_entry_price)
            for p in positions
        )
        col3.metric("미실현 손익", f"₩{unrealized:,.0f}", delta=f"{unrealized:+,.0f}")

        st.subheader("보유 종목")
        for p in positions:
            pnl_pct = ((p.current_price or p.avg_entry_price) - p.avg_entry_price) / p.avg_entry_price * 100 if p.avg_entry_price else 0
            st.write(
                f"**{p.ticker}** ({p.market}) | "
                f"{p.quantity}주 @ ₩{p.avg_entry_price:,.0f} → "
                f"₩{p.current_price or p.avg_entry_price:,.0f} "
                f"({pnl_pct:+.1f}%)"
            )
    else:
        st.info("현재 보유 포지션이 없습니다.")

    # 최근 감사 로그
    st.header("최근 이벤트")
    logs = session.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(20).all()
    if logs:
        for log in logs:
            emoji = {"PROPOSAL_CREATED": "🤖", "RISK_PASSED": "✅", "RISK_REJECTED": "❌",
                     "TRADE_EXECUTED": "💰", "KILL_SWITCH": "🚨"}.get(log.event_type, "📝")
            st.write(f"{emoji} `{log.created_at}` **{log.event_type}** — {log.detail[:100] if log.detail else ''}")
    else:
        st.write("이벤트 없음")


def render_proposals(session):
    """AI 제안 목록."""
    st.header("AI 제안 내역")

    proposals = (
        session.query(AIProposalRecord)
        .order_by(AIProposalRecord.created_at.desc())
        .limit(50)
        .all()
    )

    if not proposals:
        st.info("아직 AI 제안이 없습니다. 분석을 실행하세요.")
        return

    for p in proposals:
        color = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}.get(p.direction, "⚪")
        with st.expander(f"{color} {p.ticker} — {p.direction} (신뢰도 {p.confidence:.0%}) | {p.created_at}"):
            st.write(f"**근거:** {p.reasoning}")
            st.write(f"**목표 수익:** {p.target_return_pct:.1%} | **손절:** {p.stop_loss_pct:.1%} | **기간:** {p.time_horizon}")
            if p.catalysts:
                st.write(f"**촉매:** {p.catalysts}")
            if p.risks:
                st.write(f"**리스크:** {p.risks}")

            # 리스크 검증 결과
            risk = session.query(RiskCheckRecord).filter_by(proposal_id=p.id).first()
            if risk:
                status_emoji = "✅" if risk.status == "PASSED" else "❌"
                st.write(f"**리스크 검증:** {status_emoji} {risk.status}")
                if risk.failures:
                    st.error(f"거절 사유: {risk.failures}")
                if risk.warnings:
                    st.warning(f"경고: {risk.warnings}")


def render_trades(session):
    """거래 내역."""
    st.header("거래 내역")

    trades = (
        session.query(TradeRecord)
        .order_by(TradeRecord.executed_at.desc())
        .limit(50)
        .all()
    )

    if not trades:
        st.info("거래 내역이 없습니다.")
        return

    for t in trades:
        arrow = "🟢 매수" if t.direction == "BUY" else "🔴 매도"
        st.write(
            f"{arrow} **{t.ticker}** x{t.quantity} @ "
            f"₩{t.filled_price:,.0f} | {t.status} | {t.executed_at}"
        )


def render_settings():
    """설정 & Kill Switch."""
    st.header("시스템 설정")

    ks = KillSwitch()
    is_active = ks.is_active()

    if is_active:
        st.error("🚨 KILL SWITCH 활성 — 모든 거래가 중단되었습니다")
        if st.button("Kill Switch 해제", type="primary"):
            ks.deactivate()
            st.success("Kill Switch가 해제되었습니다.")
            st.rerun()
    else:
        st.success("✅ 시스템 정상 운영 중")
        if st.button("🚨 Kill Switch 발동", type="secondary"):
            ks.activate("대시보드에서 수동 발동")
            st.error("Kill Switch가 발동되었습니다!")
            st.rerun()

    st.subheader("시스템 정보")
    st.write(f"- 현재 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    st.write(f"- 데이터베이스: SQLite")
    st.write(f"- AI 모드: {'Claude API' if os.getenv('ANTHROPIC_API_KEY') else 'Mock (규칙 기반)'}")


if __name__ == "__main__":
    main()

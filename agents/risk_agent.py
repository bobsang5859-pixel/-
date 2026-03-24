"""리스크 에이전트. 포지션 관리 + 리스크 검증을 자율 수행."""

import json
import logging

from agents.base import BaseAgent, Tool
from core.models import AIProposal, Direction
from risk.gate import RiskGate
from risk.kill_switch import KillSwitch
from risk.position_sizer import PositionSizer

log = logging.getLogger(__name__)


def tool_check_risk(
    ticker: str, direction: str, confidence: float,
    stop_loss_pct: float, current_price: float,
    cash: float = 10_000_000, total_value: float = 10_000_000,
) -> dict:
    """리스크 게이트로 거래 제안을 검증한다."""
    proposal = AIProposal(
        ticker=ticker, direction=direction, reasoning="에이전트 제안",
        confidence=confidence, target_return_pct=0.03,
        stop_loss_pct=stop_loss_pct, time_horizon="medium",
    )
    gate = RiskGate()
    portfolio = {"positions": [], "cash": cash, "total_value": total_value}
    result = gate.check(proposal, current_price, portfolio)
    return {
        "status": result.status,
        "failures": result.failures,
        "warnings": result.warnings,
        "max_loss_pct": round(result.max_loss_pct * 100, 2),
        "cash_after_trade": round(result.cash_after_trade * 100, 1),
    }


def tool_calculate_position_size(
    confidence: float, stop_loss_pct: float,
    current_price: float, total_value: float = 10_000_000,
    cash: float = 10_000_000,
) -> dict:
    """적정 매수 수량을 계산한다."""
    proposal = AIProposal(
        ticker="CALC", direction="BUY", reasoning="계산용",
        confidence=confidence, target_return_pct=0.03,
        stop_loss_pct=stop_loss_pct, time_horizon="medium",
    )
    from risk.gate import RiskGate
    gate = RiskGate()
    portfolio = {"positions": [], "cash": cash, "total_value": total_value}
    risk_result = gate.check(proposal, current_price, portfolio)

    sizer = PositionSizer()
    qty = sizer.calculate_quantity(proposal, risk_result, current_price, total_value, cash)
    return {
        "quantity": qty,
        "total_cost": round(qty * current_price),
        "risk_pct": round(qty * current_price * stop_loss_pct / total_value * 100, 2),
    }


def tool_kill_switch_status() -> dict:
    """Kill Switch 상태를 확인한다."""
    ks = KillSwitch()
    return {"active": ks.is_active()}


def tool_kill_switch_toggle(action: str) -> dict:
    """Kill Switch를 발동/해제한다. action: 'on' 또는 'off'"""
    ks = KillSwitch()
    if action == "on":
        ks.activate("리스크 에이전트 발동")
        return {"result": "Kill Switch 발동됨"}
    elif action == "off":
        ks.deactivate()
        return {"result": "Kill Switch 해제됨"}
    return {"error": "action은 'on' 또는 'off'"}


TOOLS = [
    Tool(
        name="check_risk",
        description="거래 제안을 리스크 규칙(손실한도, 현금비중, 집중도 등)으로 검증한다",
        parameters={
            "ticker": "종목코드", "direction": "BUY/SELL",
            "confidence": "신뢰도(0~1)", "stop_loss_pct": "손절비율",
            "current_price": "현재가", "cash": "현금", "total_value": "총자산",
        },
        function=tool_check_risk,
    ),
    Tool(
        name="calculate_position_size",
        description="적정 매수 수량을 계산한다 (리스크 한도 기반)",
        parameters={
            "confidence": "신뢰도", "stop_loss_pct": "손절비율",
            "current_price": "현재가", "total_value": "총자산", "cash": "현금",
        },
        function=tool_calculate_position_size,
    ),
    Tool(
        name="kill_switch_status",
        description="Kill Switch 상태를 확인한다",
        parameters={},
        function=tool_kill_switch_status,
    ),
    Tool(
        name="kill_switch_toggle",
        description="Kill Switch를 발동(on) 또는 해제(off)한다",
        parameters={"action": "on 또는 off"},
        function=tool_kill_switch_toggle,
    ),
]


def create_risk_agent() -> BaseAgent:
    return BaseAgent(
        name="리스크 에이전트",
        role="리스크 관리 전문가. 모든 거래 제안을 절대 규칙으로 검증하고, 포지션 크기를 결정하며, 위험 상황에서 Kill Switch를 발동합니다. 안전이 최우선입니다.",
        tools=TOOLS,
        max_iterations=3,
    )

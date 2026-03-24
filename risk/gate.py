"""리스크 게이트. 코드 기반 절대 규칙. LLM이 아니라 if문이 판단한다."""

import logging
from dataclasses import dataclass, field

from core.models import AIProposal, RiskCheckResult

log = logging.getLogger(__name__)


@dataclass
class RiskLimits:
    """절대 규칙. 이 값을 넘으면 무조건 거절."""

    max_single_trade_loss_pct: float = 0.02  # 한 거래 최대 손실: 자산의 2%
    max_position_pct: float = 0.15  # 한 종목 최대 비중: 15%
    max_positions: int = 12  # 최대 포지션 수
    max_sector_pct: float = 0.35  # 섹터 최대 비중: 35%
    max_correlation: float = 0.70  # 포지션 간 최대 상관계수
    min_cash_pct: float = 0.20  # 최소 현금 비중: 20%
    max_daily_loss_pct: float = 0.05  # 일일 최대 손실: 5%
    min_confidence: float = 0.65  # AI 최소 신뢰도
    max_confidence_for_full: float = 0.80  # 이 이상이면 전량, 미만이면 50%


class RiskGate:
    """
    코드 기반 리스크 검증.
    Claude에게 "이거 위험한가요?" 라고 묻지 않는다.
    if문으로 판단한다.
    """

    def __init__(self, limits: RiskLimits | None = None):
        self.limits = limits or RiskLimits()

    def check(
        self,
        proposal: AIProposal,
        current_price: float,
        portfolio: dict,  # {positions: [...], cash: float, total_value: float}
        correlation_map: dict | None = None,
        today_loss: float = 0.0,
    ) -> RiskCheckResult:
        """절대 규칙 기반 검증. 하나라도 실패하면 REJECTED."""
        correlation_map = correlation_map or {}
        failures = []
        warnings = []
        checks = []

        total_value = portfolio["total_value"]
        cash = portfolio["cash"]
        positions = portfolio.get("positions", [])

        if total_value <= 0:
            return RiskCheckResult(
                status="REJECTED",
                proposal=proposal,
                checks_performed=["총 자산 검증"],
                failures=["총 자산이 0 이하"],
                max_loss_amount=0,
                max_loss_pct=0,
                position_concentration=0,
                cash_after_trade=0,
            )

        # --- CHECK 1: AI 신뢰도 ---
        checks.append("AI 신뢰도 검증")
        if proposal.confidence < self.limits.min_confidence:
            failures.append(
                f"AI 신뢰도 {proposal.confidence:.2f} < 한도 {self.limits.min_confidence}"
            )
        elif proposal.confidence < self.limits.max_confidence_for_full:
            warnings.append(
                f"신뢰도 {proposal.confidence:.2f}: 수량 50% 제한 적용"
            )

        # --- CHECK 2: 최대 손실액 ---
        checks.append("단일 거래 최대 손실 검증")
        stop_loss_per_share = current_price * proposal.stop_loss_pct
        max_position_value = total_value * self.limits.max_position_pct
        max_quantity = int(max_position_value / current_price) if current_price > 0 else 0
        max_loss = max_quantity * stop_loss_per_share
        max_loss_pct = max_loss / total_value if total_value > 0 else 0

        if max_loss_pct > self.limits.max_single_trade_loss_pct:
            adjusted_qty = int(
                (total_value * self.limits.max_single_trade_loss_pct)
                / stop_loss_per_share
            ) if stop_loss_per_share > 0 else 0
            if adjusted_qty < 1:
                failures.append(
                    f"손절폭이 너무 넓어 1주도 매수 불가 (손절 {proposal.stop_loss_pct:.1%})"
                )
            else:
                warnings.append(
                    f"리스크 한도 준수를 위해 수량 {max_quantity}→{adjusted_qty}주로 제한"
                )

        # --- CHECK 3: 포지션 수 ---
        checks.append("포지션 수 검증")
        current_positions = len(positions)
        if proposal.direction.value == "BUY" and current_positions >= self.limits.max_positions:
            failures.append(
                f"포지션 수 {current_positions} >= 한도 {self.limits.max_positions}"
            )

        # --- CHECK 4: 현금 비중 ---
        checks.append("현금 비중 검증")
        estimated_cost = max_quantity * current_price if proposal.direction.value == "BUY" else 0
        cash_after = cash - estimated_cost
        cash_pct_after = cash_after / total_value if total_value > 0 else 0

        if proposal.direction.value == "BUY" and cash_pct_after < self.limits.min_cash_pct:
            failures.append(
                f"거래 후 현금 비중 {cash_pct_after:.1%} < 한도 {self.limits.min_cash_pct:.0%}"
            )

        # --- CHECK 5: 종목 집중도 ---
        checks.append("종목 집중도 검증")
        existing_value = sum(
            p["quantity"] * p["current_price"]
            for p in positions
            if p["ticker"] == proposal.ticker
        )
        new_total = (
            existing_value + (max_quantity * current_price)
            if proposal.direction.value == "BUY"
            else existing_value
        )
        concentration = new_total / total_value if total_value > 0 else 0

        if concentration > self.limits.max_position_pct:
            failures.append(
                f"종목 집중도 {concentration:.1%} > 한도 {self.limits.max_position_pct:.0%}"
            )

        # --- CHECK 6: 상관관계 ---
        checks.append("포지션 간 상관관계 검증")
        correlated = []
        for pos in positions:
            key = tuple(sorted([proposal.ticker, pos["ticker"]]))
            corr = correlation_map.get(key, 0.0)
            if corr > self.limits.max_correlation:
                correlated.append(pos["ticker"])
                failures.append(
                    f"{proposal.ticker}↔{pos['ticker']} 상관계수 {corr:.2f} "
                    f"> 한도 {self.limits.max_correlation}"
                )

        # --- CHECK 7: 일일 손실 누적 ---
        checks.append("일일 누적 손실 검증")
        if total_value > 0 and today_loss / total_value > self.limits.max_daily_loss_pct:
            failures.append(
                f"금일 누적 손실 {today_loss / total_value:.1%} > "
                f"한도 {self.limits.max_daily_loss_pct:.0%}. 신규 거래 중단."
            )

        # --- 결과 ---
        status = "REJECTED" if failures else "PASSED"

        if status == "REJECTED":
            log.warning(
                f"리스크 게이트 거절: {proposal.ticker} {proposal.direction.value} | {failures}"
            )
        else:
            log.info(f"리스크 게이트 통과: {proposal.ticker} {proposal.direction.value}")

        return RiskCheckResult(
            status=status,
            proposal=proposal,
            checks_performed=checks,
            failures=failures,
            warnings=warnings,
            max_loss_amount=max_loss,
            max_loss_pct=max_loss_pct,
            position_concentration=concentration,
            cash_after_trade=cash_pct_after,
            correlated_positions=correlated,
        )

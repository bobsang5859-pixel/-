"""통합 테스트. 모듈 간 연동을 검증한다."""

import json
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from core.models import (
    AIProposal,
    Direction,
    FundamentalPacket,
    IndicatorPacket,
    MarketType,
    TradeOrder,
)
from execution.broker_mock import MockBroker
from execution.order_executor import OrderExecutor
from execution.position_manager import PositionManager
from risk.correlation import calculate_correlation_matrix
from risk.gate import RiskGate, RiskLimits
from risk.kill_switch import KILL_SWITCH_FILE, KillSwitch
from risk.position_sizer import PositionSizer
from storage.database import Database
from storage.queries import add_audit_log, save_ai_proposal, save_risk_check


# ============================================================
# W3 통합 테스트: 데이터 파이프라인 (지표 → 펀더멘털 → 패킷 조립)
# ============================================================


def _make_indicator_packet(**overrides) -> IndicatorPacket:
    """테스트용 IndicatorPacket 생성."""
    defaults = dict(
        ticker="AAPL", market=MarketType.US, timestamp=datetime.now(),
        current_price=250.0, prev_close=248.0, change_pct=0.81,
        volume=35_000_000, avg_volume_20d=40_000_000,
        rsi_14=45.0, macd_value=-2.5, macd_signal=-1.8, macd_histogram=-0.7,
        bb_upper=270.0, bb_middle=258.0, bb_lower=246.0, bb_pct_b=0.17,
        atr_20=5.5, ma_5=249.0, ma_20=258.0, ma_60=262.0, ma_120=265.0,
        obv=1_000_000_000,
        trend_short="down", trend_medium="down",
        golden_cross=False, death_cross=False,
    )
    defaults.update(overrides)
    return IndicatorPacket(**defaults)


def _make_fundamental_packet(**overrides) -> FundamentalPacket:
    defaults = dict(
        ticker="AAPL", market=MarketType.US, timestamp=datetime.now(),
        per=32.0, pbr=42.0, roe=1.52, debt_ratio=1.87,
        dividend_yield=0.005, market_cap=3.7e12,
    )
    defaults.update(overrides)
    return FundamentalPacket(**defaults)


def _make_ai_proposal(**overrides) -> AIProposal:
    defaults = dict(
        ticker="AAPL", direction=Direction.BUY, reasoning="RSI oversold with MACD convergence",
        confidence=0.78, target_return_pct=0.03, stop_loss_pct=0.02,
        time_horizon="medium",
        catalysts=["RSI oversold", "MACD convergence"],
        risks=["Broad market weakness"],
    )
    defaults.update(overrides)
    return AIProposal(**defaults)


class TestDataPipeline:
    """데이터 수집 → 지표 계산 → 펀더멘털 패킷 조립 통합 검증."""

    def test_indicator_packet_serialization(self):
        """IndicatorPacket이 JSON으로 직렬화 가능한지 확인."""
        packet = _make_indicator_packet()
        data = packet.model_dump()
        assert data["ticker"] == "AAPL"
        assert data["rsi_14"] == 45.0
        json_str = json.dumps(data, default=str)
        assert "AAPL" in json_str

    def test_fundamental_packet_optional_fields(self):
        """FundamentalPacket의 선택 필드가 None이어도 동작."""
        packet = FundamentalPacket(
            ticker="UNKNOWN", market=MarketType.US, timestamp=datetime.now(),
        )
        assert packet.per is None
        assert packet.market_cap is None

    def test_indicator_and_fundamental_combined(self):
        """지표 + 펀더멘털 데이터를 함께 AI 프롬프트 입력으로 조합."""
        indicators = _make_indicator_packet()
        fundamentals = _make_fundamental_packet()

        # AI 입력 데이터 패킷 조립 (market_interpreter가 하는 것과 동일)
        combined = {
            "ticker": indicators.ticker,
            "technical": {
                "rsi_14": indicators.rsi_14,
                "macd": indicators.macd_value,
                "bb_pct_b": indicators.bb_pct_b,
                "trend": indicators.trend_short,
            },
            "fundamental": {
                "per": fundamentals.per,
                "roe": fundamentals.roe,
            },
        }
        json_str = json.dumps(combined, ensure_ascii=False)
        assert "rsi_14" in json_str
        assert "per" in json_str


# ============================================================
# W4 통합 테스트: 리스크 게이트 + 포지션 사이저 + 주문 실행
# ============================================================


class TestRiskPipeline:
    """AI 제안 → 리스크 검증 → 포지션 사이징 → 주문 생성 통합 테스트."""

    def test_full_buy_flow(self):
        """BUY 제안: 리스크 통과 → 수량 결정 → 주문 실행."""
        gate = RiskGate()
        sizer = PositionSizer()
        broker = MockBroker(initial_cash=10_000_000)
        broker.set_price("AAPL", 250.0)
        executor = OrderExecutor(broker)

        proposal = _make_ai_proposal(confidence=0.85)
        portfolio = {
            "positions": [], "cash": 10_000_000, "total_value": 10_000_000,
        }

        # 1. 리스크 검증
        risk_result = gate.check(proposal, current_price=250.0, portfolio=portfolio)
        assert risk_result.status == "PASSED"

        # 2. 수량 결정
        qty = sizer.calculate_quantity(
            proposal, risk_result,
            current_price=250.0, total_value=10_000_000, cash=10_000_000,
        )
        assert qty > 0

        # 3. 주문 생성 + 실행
        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=qty,
            stop_loss_price=250.0 * (1 - proposal.stop_loss_pct),
            take_profit_price=250.0 * (1 + proposal.target_return_pct),
            ai_proposal_id=proposal.id,
            risk_check_id=risk_result.id,
        )
        result = executor.execute(order)
        assert result.status.value == "FILLED"
        assert result.filled_quantity == qty

    def test_low_confidence_reduces_quantity(self):
        """낮은 신뢰도(0.65~0.80)는 수량 50%."""
        sizer = PositionSizer()
        proposal_high = _make_ai_proposal(confidence=0.85)
        proposal_low = _make_ai_proposal(confidence=0.72)

        risk_result = RiskGate().check(
            proposal_high, current_price=250.0,
            portfolio={"positions": [], "cash": 10_000_000, "total_value": 10_000_000},
        )

        qty_high = sizer.calculate_quantity(
            proposal_high, risk_result, 250.0, 10_000_000, 10_000_000,
        )
        qty_low = sizer.calculate_quantity(
            proposal_low, risk_result, 250.0, 10_000_000, 10_000_000,
        )
        assert qty_low < qty_high
        assert qty_low == qty_high // 2

    def test_risk_rejection_blocks_order(self):
        """리스크 거절 시 수량 0 → 주문 생성 불가."""
        gate = RiskGate()
        sizer = PositionSizer()
        proposal = _make_ai_proposal(confidence=0.40)  # 신뢰도 미달

        portfolio = {"positions": [], "cash": 10_000_000, "total_value": 10_000_000}
        risk_result = gate.check(proposal, current_price=250.0, portfolio=portfolio)
        assert risk_result.status == "REJECTED"

        qty = sizer.calculate_quantity(
            proposal, risk_result, 250.0, 10_000_000, 10_000_000,
        )
        assert qty == 0

    def test_kill_switch_blocks_everything(self):
        """Kill Switch 발동 시 모든 거래 차단."""
        ks = KillSwitch()
        try:
            ks.activate("테스트 발동")
            assert ks.is_active()

            from core.exceptions import KillSwitchActivatedError
            with pytest.raises(KillSwitchActivatedError):
                ks.ensure_safe()
        finally:
            ks.deactivate()

    def test_position_manager_tracks_trades(self):
        """PositionManager가 거래 결과를 올바르게 추적."""
        broker = MockBroker(initial_cash=10_000_000)
        broker.set_price("AAPL", 250.0)
        executor = OrderExecutor(broker)
        pos_mgr = PositionManager()

        # 매수
        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=10, stop_loss_price=245.0, take_profit_price=260.0,
            ai_proposal_id="test", risk_check_id="test",
        )
        result = executor.execute(order)
        pos_mgr.update_from_trade(
            "AAPL", MarketType.US, result, Direction.BUY,
            stop_loss_price=245.0, take_profit_price=260.0, sector="Technology",
        )

        assert "AAPL" in pos_mgr.positions
        assert pos_mgr.positions["AAPL"].quantity == 10

        # 포트폴리오 딕셔너리 생성
        portfolio = pos_mgr.get_portfolio_dict(broker.cash)
        assert len(portfolio["positions"]) == 1
        assert portfolio["total_value"] > 0

    def test_stop_loss_detection(self):
        """손절가 도달 감지."""
        pos_mgr = PositionManager()
        pos_mgr.positions["AAPL"] = MagicMock(
            ticker="AAPL", current_price=240.0,
            stop_loss_price=245.0, take_profit_price=260.0,
        )

        triggers = pos_mgr.check_stop_loss_take_profit()
        assert len(triggers) == 1
        assert triggers[0]["reason"] == "stop_loss"

    def test_take_profit_detection(self):
        """익절가 도달 감지."""
        pos_mgr = PositionManager()
        pos_mgr.positions["AAPL"] = MagicMock(
            ticker="AAPL", current_price=265.0,
            stop_loss_price=245.0, take_profit_price=260.0,
        )

        triggers = pos_mgr.check_stop_loss_take_profit()
        assert len(triggers) == 1
        assert triggers[0]["reason"] == "take_profit"


class TestDatabaseIntegration:
    """DB 저장/조회 통합 테스트."""

    def setup_method(self):
        """인메모리 SQLite DB 사용."""
        self.db = Database(url="sqlite:///:memory:")
        self.db.create_tables()
        self.session = self.db.get_session()

    def teardown_method(self):
        self.session.close()

    def test_save_and_query_proposal(self):
        """AI 제안 저장 + 조회."""
        proposal = _make_ai_proposal()
        save_ai_proposal(self.session, proposal)

        from storage.models_db import AIProposalRecord
        record = self.session.query(AIProposalRecord).filter_by(id=proposal.id).first()
        assert record is not None
        assert record.ticker == "AAPL"
        assert record.direction == "BUY"
        assert record.confidence == proposal.confidence

    def test_save_risk_check(self):
        """리스크 검증 결과 저장."""
        proposal = _make_ai_proposal()
        gate = RiskGate()
        portfolio = {"positions": [], "cash": 10_000_000, "total_value": 10_000_000}
        risk_result = gate.check(proposal, 250.0, portfolio)

        save_ai_proposal(self.session, proposal)
        save_risk_check(self.session, risk_result)

        from storage.models_db import RiskCheckRecord
        record = self.session.query(RiskCheckRecord).filter_by(id=risk_result.id).first()
        assert record is not None
        assert record.status == "PASSED"

    def test_audit_log(self):
        """감사 로그 기록."""
        add_audit_log(self.session, "PROPOSAL_CREATED", {
            "ticker": "AAPL", "direction": "BUY",
        })

        from storage.models_db import AuditLog
        logs = self.session.query(AuditLog).all()
        assert len(logs) == 1
        assert logs[0].event_type == "PROPOSAL_CREATED"


class TestFullE2EPipeline:
    """
    전체 E2E 파이프라인 (AI 호출은 mock).
    데이터 수집 → 지표 계산 → AI 판단(mock) → 리스크 검증 → 수량 결정 → 주문 실행
    """

    def test_complete_pipeline_with_mock_ai(self):
        """전체 파이프라인을 mock AI로 E2E 테스트."""
        # 컴포넌트 초기화
        gate = RiskGate()
        sizer = PositionSizer()
        broker = MockBroker(initial_cash=10_000_000)
        executor = OrderExecutor(broker)
        pos_mgr = PositionManager()
        ks = KillSwitch()

        # Kill Switch 비활성 확인
        ks.ensure_safe()

        # AI 제안 (mock — 실제 Claude 호출 없음)
        indicators = _make_indicator_packet(rsi_14=35.0, trend_short="down")
        proposal = _make_ai_proposal(
            ticker="AAPL", direction=Direction.BUY,
            confidence=0.78, stop_loss_pct=0.02, target_return_pct=0.03,
        )

        # 리스크 검증
        portfolio = pos_mgr.get_portfolio_dict(broker.cash)
        risk_result = gate.check(
            proposal, current_price=indicators.current_price,
            portfolio=portfolio,
        )
        assert risk_result.status == "PASSED"

        # 수량 결정
        qty = sizer.calculate_quantity(
            proposal, risk_result,
            current_price=indicators.current_price,
            total_value=portfolio["total_value"],
            cash=portfolio["cash"],
        )
        assert qty > 0

        # 주문 실행
        broker.set_price("AAPL", indicators.current_price)
        order = TradeOrder(
            ticker="AAPL", market=MarketType.US, direction=Direction.BUY,
            quantity=qty,
            stop_loss_price=indicators.current_price * (1 - proposal.stop_loss_pct),
            take_profit_price=indicators.current_price * (1 + proposal.target_return_pct),
            ai_proposal_id=proposal.id,
            risk_check_id=risk_result.id,
        )
        trade_result = executor.execute(order)
        assert trade_result.status.value == "FILLED"

        # 포지션 업데이트
        pos_mgr.update_from_trade(
            "AAPL", MarketType.US, trade_result, Direction.BUY,
            stop_loss_price=order.stop_loss_price,
            take_profit_price=order.take_profit_price,
            sector="Technology",
        )
        assert "AAPL" in pos_mgr.positions

        # 거래 후 포트폴리오 상태 확인
        balance = broker.get_balance()
        assert balance["total_value"] > 0
        assert balance["cash"] < 10_000_000  # 현금이 줄었어야 함

    def test_pipeline_with_multiple_stocks(self):
        """여러 종목 순차 분석 + 리스크 누적."""
        gate = RiskGate()
        sizer = PositionSizer()
        broker = MockBroker(initial_cash=10_000_000)
        executor = OrderExecutor(broker)
        pos_mgr = PositionManager()

        stocks = [
            ("AAPL", 250.0), ("MSFT", 370.0), ("NVDA", 175.0),
        ]

        for ticker, price in stocks:
            proposal = _make_ai_proposal(
                ticker=ticker, confidence=0.82,
                stop_loss_pct=0.02, target_return_pct=0.03,
            )

            portfolio = pos_mgr.get_portfolio_dict(broker.cash)
            risk_result = gate.check(proposal, price, portfolio)

            if risk_result.status != "PASSED":
                continue

            qty = sizer.calculate_quantity(
                proposal, risk_result, price,
                portfolio["total_value"], portfolio["cash"],
            )
            if qty == 0:
                continue

            broker.set_price(ticker, price)
            order = TradeOrder(
                ticker=ticker, market=MarketType.US, direction=Direction.BUY,
                quantity=qty,
                stop_loss_price=price * 0.98,
                take_profit_price=price * 1.03,
                ai_proposal_id=proposal.id,
                risk_check_id=risk_result.id,
            )
            result = executor.execute(order)
            if result.status.value == "FILLED":
                pos_mgr.update_from_trade(
                    ticker, MarketType.US, result, Direction.BUY,
                    stop_loss_price=price * 0.98,
                    take_profit_price=price * 1.03,
                )

        # 최소 1개 이상 포지션 보유
        assert len(pos_mgr.positions) >= 1
        balance = broker.get_balance()
        # 현금 비중 20% 이상 유지 확인
        cash_pct = balance["cash"] / balance["total_value"]
        assert cash_pct >= 0.19  # 약간의 슬리피지 허용

    def test_daily_loss_triggers_kill_switch(self):
        """일일 손실 5% 초과 시 Kill Switch 발동 → 신규 거래 차단."""
        ks = KillSwitch(daily_loss_trigger_pct=0.05)
        gate = RiskGate()

        try:
            # 일일 손실 6%
            triggered = ks.check_daily_loss(0.06)
            assert triggered
            assert ks.is_active()

            # 리스크 게이트에서도 일일 손실 초과로 거절
            proposal = _make_ai_proposal()
            portfolio = {"positions": [], "cash": 9_400_000, "total_value": 9_400_000}
            result = gate.check(
                proposal, 250.0, portfolio,
                today_loss=600_000,  # 6% of original 10M
            )
            # total_value가 9.4M이므로 600K/9.4M = 6.38% > 5%
            assert result.status == "REJECTED"
        finally:
            ks.deactivate()

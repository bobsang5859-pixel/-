"""Pydantic 데이터 모델. 시스템 전체의 데이터 계약."""

from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class Direction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MarketType(str, Enum):
    KR = "KR"
    US = "US"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    PARTIAL = "PARTIAL"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class IndicatorPacket(BaseModel):
    """계산 엔진이 생성하는 기술 지표 패킷. 모든 값은 코드로 계산됨."""

    ticker: str
    market: MarketType
    timestamp: datetime

    # 가격 데이터
    current_price: float
    prev_close: float
    change_pct: float
    volume: int
    avg_volume_20d: int

    # 기술 지표 (pandas_ta로 계산)
    rsi_14: float
    macd_value: float
    macd_signal: float
    macd_histogram: float
    bb_upper: float
    bb_middle: float
    bb_lower: float
    bb_pct_b: float
    atr_20: float
    ma_5: float
    ma_20: float
    ma_60: float
    ma_120: float
    obv: float

    # 추세 판단 (코드로 계산)
    trend_short: str  # "up" / "down" / "sideways"
    trend_medium: str
    golden_cross: bool
    death_cross: bool

    @field_validator("rsi_14")
    @classmethod
    def rsi_must_be_valid(cls, v):
        if not 0 <= v <= 100:
            raise ValueError(f"RSI must be 0~100, got {v}")
        return round(v, 2)


class FundamentalPacket(BaseModel):
    """펀더멘털 계산기가 생성하는 재무 데이터 패킷."""

    ticker: str
    market: MarketType
    timestamp: datetime

    per: Optional[float] = None
    pbr: Optional[float] = None
    roe: Optional[float] = None
    debt_ratio: Optional[float] = None
    revenue_growth_yoy: Optional[float] = None
    op_income_growth_yoy: Optional[float] = None
    net_income_growth_yoy: Optional[float] = None
    dividend_yield: Optional[float] = None
    market_cap: Optional[float] = None


class AIProposal(BaseModel):
    """Claude가 반환하는 매매 제안. 판단만, 계산은 없음."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    ticker: str
    direction: Direction
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)
    target_return_pct: float
    stop_loss_pct: float
    time_horizon: str  # "short" / "medium" / "long"
    catalysts: list[str] = []
    risks: list[str] = []
    created_at: datetime = Field(default_factory=datetime.now)

    @field_validator("confidence")
    @classmethod
    def round_confidence(cls, v):
        return round(v, 3)

    @field_validator("stop_loss_pct")
    @classmethod
    def stop_loss_must_be_positive(cls, v):
        if v <= 0:
            raise ValueError(f"stop_loss_pct must be > 0, got {v}")
        return v


class RiskCheckResult(BaseModel):
    """리스크 게이트의 검증 결과."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    status: str  # "PASSED" / "REJECTED"
    proposal: AIProposal
    checks_performed: list[str]
    failures: list[str] = []
    warnings: list[str] = []

    max_loss_amount: float
    max_loss_pct: float
    position_concentration: float
    cash_after_trade: float
    correlated_positions: list[str] = []
    checked_at: datetime = Field(default_factory=datetime.now)


class TradeOrder(BaseModel):
    """실제 거래 주문."""

    order_id: str = Field(default_factory=lambda: str(uuid4()))
    ticker: str
    market: MarketType
    direction: Direction
    quantity: int
    order_type: str = "market"  # "market" / "limit"
    limit_price: Optional[float] = None
    stop_loss_price: float
    take_profit_price: float
    created_at: datetime = Field(default_factory=datetime.now)
    approved_by: str = "user"
    ai_proposal_id: str
    risk_check_id: str


class TradeResult(BaseModel):
    """거래 실행 결과."""

    order_id: str
    status: OrderStatus
    filled_quantity: int = 0
    filled_price: float = 0.0
    commission: float = 0.0
    executed_at: datetime = Field(default_factory=datetime.now)
    broker_order_id: str = ""
    notes: str = ""


class PortfolioSnapshot(BaseModel):
    """포트폴리오 일일 스냅샷."""

    date: str  # YYYY-MM-DD
    total_value: float
    cash: float
    invested: float
    daily_pnl: float
    daily_pnl_pct: float
    cumulative_pnl: float
    cumulative_pnl_pct: float
    num_positions: int
    num_trades_today: int
    sharpe_ratio: Optional[float] = None
    max_drawdown: Optional[float] = None
    win_rate: Optional[float] = None


class Position(BaseModel):
    """현재 보유 포지션."""

    ticker: str
    market: MarketType
    quantity: int
    avg_entry_price: float
    current_price: float = 0.0
    stop_loss_price: float
    take_profit_price: float
    opened_at: datetime = Field(default_factory=datetime.now)
    sector: str = ""

    @property
    def market_value(self) -> float:
        return self.quantity * self.current_price

    @property
    def unrealized_pnl(self) -> float:
        return self.quantity * (self.current_price - self.avg_entry_price)

    @property
    def unrealized_pnl_pct(self) -> float:
        if self.avg_entry_price == 0:
            return 0.0
        return (self.current_price - self.avg_entry_price) / self.avg_entry_price

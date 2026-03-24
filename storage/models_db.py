"""SQLAlchemy ORM 모델. DB 스키마 정의."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Watchlist(Base):
    __tablename__ = "watchlist"

    ticker = Column(String, primary_key=True)
    market = Column(String, nullable=False)
    name = Column(String, default="")
    sector = Column(String, default="")
    added_at = Column(DateTime, default=datetime.now)
    active = Column(Boolean, default=True)


class PriceCache(Base):
    __tablename__ = "price_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String, nullable=False, index=True)
    date = Column(String, nullable=False)
    open = Column(Float)
    high = Column(Float)
    low = Column(Float)
    close = Column(Float)
    volume = Column(Integer)
    fetched_at = Column(DateTime, default=datetime.now)

    __table_args__ = (Index("uq_price_ticker_date", "ticker", "date", unique=True),)


class Indicator(Base):
    __tablename__ = "indicators"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String, nullable=False, index=True)
    date = Column(String, nullable=False)
    rsi_14 = Column(Float)
    macd_value = Column(Float)
    macd_signal = Column(Float)
    macd_histogram = Column(Float)
    bb_upper = Column(Float)
    bb_middle = Column(Float)
    bb_lower = Column(Float)
    bb_pct_b = Column(Float)
    atr_20 = Column(Float)
    ma_5 = Column(Float)
    ma_20 = Column(Float)
    ma_60 = Column(Float)
    ma_120 = Column(Float)
    obv = Column(Float)
    trend_short = Column(String)
    trend_medium = Column(String)
    golden_cross = Column(Boolean)
    death_cross = Column(Boolean)
    calculated_at = Column(DateTime, default=datetime.now)

    __table_args__ = (Index("uq_ind_ticker_date", "ticker", "date", unique=True),)


class Fundamental(Base):
    __tablename__ = "fundamentals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String, nullable=False, index=True)
    date = Column(String, nullable=False)
    per = Column(Float)
    pbr = Column(Float)
    roe = Column(Float)
    debt_ratio = Column(Float)
    revenue_growth_yoy = Column(Float)
    op_income_growth_yoy = Column(Float)
    net_income_growth_yoy = Column(Float)
    dividend_yield = Column(Float)
    market_cap = Column(Float)
    fetched_at = Column(DateTime, default=datetime.now)

    __table_args__ = (Index("uq_fund_ticker_date", "ticker", "date", unique=True),)


class AIProposalRecord(Base):
    __tablename__ = "ai_proposals"

    id = Column(String, primary_key=True)
    ticker = Column(String, nullable=False, index=True)
    direction = Column(String, nullable=False)
    reasoning = Column(Text)
    confidence = Column(Float)
    target_return_pct = Column(Float)
    stop_loss_pct = Column(Float)
    time_horizon = Column(String)
    catalysts = Column(Text)  # JSON array
    risks = Column(Text)  # JSON array
    raw_response = Column(Text)
    created_at = Column(DateTime, default=datetime.now)


class RiskCheckRecord(Base):
    __tablename__ = "risk_checks"

    id = Column(String, primary_key=True)
    proposal_id = Column(String, nullable=False)
    status = Column(String, nullable=False)
    failures = Column(Text)  # JSON array
    warnings = Column(Text)  # JSON array
    max_loss_amount = Column(Float)
    max_loss_pct = Column(Float)
    position_concentration = Column(Float)
    cash_after_trade = Column(Float)
    checked_at = Column(DateTime, default=datetime.now)


class PositionRecord(Base):
    __tablename__ = "positions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String, nullable=False)
    market = Column(String, nullable=False)
    quantity = Column(Integer, nullable=False)
    avg_entry_price = Column(Float, nullable=False)
    current_price = Column(Float)
    stop_loss_price = Column(Float)
    take_profit_price = Column(Float)
    sector = Column(String, default="")
    opened_at = Column(DateTime, default=datetime.now)
    closed_at = Column(DateTime, nullable=True)
    close_reason = Column(String, nullable=True)
    pnl = Column(Float, nullable=True)
    pnl_pct = Column(Float, nullable=True)


class TradeRecord(Base):
    __tablename__ = "trades"

    id = Column(String, primary_key=True)
    ticker = Column(String, nullable=False, index=True)
    market = Column(String, nullable=False)
    direction = Column(String, nullable=False)
    quantity = Column(Integer, nullable=False)
    order_type = Column(String, nullable=False)
    limit_price = Column(Float, nullable=True)
    filled_price = Column(Float, nullable=True)
    filled_quantity = Column(Integer, nullable=True)
    commission = Column(Float, nullable=True)
    status = Column(String, nullable=False, index=True)
    broker_order_id = Column(String, nullable=True)
    proposal_id = Column(String, nullable=True)
    risk_check_id = Column(String, nullable=True)
    approved_by = Column(String, nullable=True)
    ordered_at = Column(DateTime, nullable=True)
    executed_at = Column(DateTime, nullable=True)
    notes = Column(Text, default="")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String, nullable=False, index=True)
    detail = Column(Text)
    created_at = Column(DateTime, default=datetime.now)


class DailySnapshot(Base):
    __tablename__ = "daily_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(String, nullable=False, unique=True)
    total_value = Column(Float)
    cash = Column(Float)
    invested = Column(Float)
    daily_pnl = Column(Float)
    daily_pnl_pct = Column(Float)
    cumulative_pnl = Column(Float)
    cumulative_pnl_pct = Column(Float)
    num_positions = Column(Integer)
    num_trades_today = Column(Integer)
    sharpe_ratio = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=True)
    win_rate = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

"""Feature Store. 모든 판단의 경험(지표+결정+결과)을 저장한다."""

import json
import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "twin_store.db"


class Base(DeclarativeBase):
    pass


class Experience(Base):
    """하나의 판단 경험. 지표 → 결정 → 결과."""
    __tablename__ = "experiences"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.now)
    ticker = Column(String, nullable=False)
    market = Column(String, default="US")

    # 판단 시점의 지표 (Feature)
    rsi_14 = Column(Float)
    macd_value = Column(Float)
    macd_histogram = Column(Float)
    bb_pct_b = Column(Float)
    atr_20 = Column(Float)
    trend_short = Column(String)
    trend_medium = Column(String)
    volume_ratio = Column(Float)  # 거래량 / 20일 평균
    ma_cross = Column(String)  # "golden" / "death" / "none"

    # 펀더멘털
    per = Column(Float)
    roe = Column(Float)

    # 결정 (Label)
    decision = Column(String)  # BUY / SELL / HOLD
    confidence = Column(Float)
    agent_name = Column(String)

    # 결과 (나중에 업데이트)
    price_at_decision = Column(Float)
    price_after_5d = Column(Float)
    price_after_20d = Column(Float)
    outcome_5d_pct = Column(Float)
    outcome_20d_pct = Column(Float)
    was_correct = Column(Integer)  # 1=맞음, 0=틀림, NULL=미확인

    # 메타
    raw_indicators = Column(Text)  # 전체 지표 JSON


class FeatureStore:
    """경험 저장소."""

    def __init__(self):
        self.engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def save_experience(
        self,
        ticker: str,
        indicators: dict,
        decision: str,
        confidence: float,
        agent_name: str = "analyst",
        market: str = "US",
    ) -> int:
        """판단 경험을 저장한다. 결과는 나중에 업데이트."""
        session = self.Session()
        vol_ratio = indicators.get("volume", 0) / max(indicators.get("avg_volume_20d", 1), 1)

        ma_cross = "none"
        if indicators.get("golden_cross"):
            ma_cross = "golden"
        elif indicators.get("death_cross"):
            ma_cross = "death"

        exp = Experience(
            ticker=ticker,
            market=market,
            rsi_14=indicators.get("rsi_14"),
            macd_value=indicators.get("macd_value"),
            macd_histogram=indicators.get("macd_histogram"),
            bb_pct_b=indicators.get("bb_pct_b"),
            atr_20=indicators.get("atr_20"),
            trend_short=indicators.get("trend_short"),
            trend_medium=indicators.get("trend_medium"),
            volume_ratio=round(vol_ratio, 2),
            ma_cross=ma_cross,
            per=indicators.get("per"),
            roe=indicators.get("roe"),
            decision=decision,
            confidence=confidence,
            agent_name=agent_name,
            price_at_decision=indicators.get("current_price"),
            raw_indicators=json.dumps(indicators, ensure_ascii=False, default=str),
        )
        session.add(exp)
        session.commit()
        exp_id = exp.id
        session.close()
        log.info(f"[FeatureStore] 경험 저장: #{exp_id} {ticker} {decision}")
        return exp_id

    def update_outcome(self, exp_id: int, price_after_5d: float = None, price_after_20d: float = None):
        """거래 결과를 업데이트한다."""
        session = self.Session()
        exp = session.query(Experience).filter_by(id=exp_id).first()
        if not exp or not exp.price_at_decision:
            session.close()
            return

        if price_after_5d is not None:
            exp.price_after_5d = price_after_5d
            exp.outcome_5d_pct = round(
                (price_after_5d - exp.price_at_decision) / exp.price_at_decision * 100, 2
            )

        if price_after_20d is not None:
            exp.price_after_20d = price_after_20d
            exp.outcome_20d_pct = round(
                (price_after_20d - exp.price_at_decision) / exp.price_at_decision * 100, 2
            )

        # 정답 판단
        if exp.outcome_5d_pct is not None:
            if exp.decision == "BUY":
                exp.was_correct = 1 if exp.outcome_5d_pct > 0 else 0
            elif exp.decision == "SELL":
                exp.was_correct = 1 if exp.outcome_5d_pct < 0 else 0
            else:
                exp.was_correct = 1 if abs(exp.outcome_5d_pct) < 2 else 0

        session.commit()
        session.close()

    def get_training_data(self, min_samples: int = 20):
        """학습용 데이터를 반환한다. (지표 → 결과)"""
        session = self.Session()
        exps = (
            session.query(Experience)
            .filter(Experience.was_correct.isnot(None))
            .all()
        )
        session.close()

        if len(exps) < min_samples:
            return None, None

        features = []
        labels = []
        for e in exps:
            features.append({
                "rsi_14": e.rsi_14 or 50,
                "macd_histogram": e.macd_histogram or 0,
                "bb_pct_b": e.bb_pct_b or 0.5,
                "atr_20": e.atr_20 or 0,
                "volume_ratio": e.volume_ratio or 1,
                "trend_short": {"up": 1, "down": -1}.get(e.trend_short, 0),
                "trend_medium": {"up": 1, "down": -1}.get(e.trend_medium, 0),
                "ma_cross": {"golden": 1, "death": -1}.get(e.ma_cross, 0),
                "per": e.per or 20,
                "roe": e.roe or 0,
            })
            # 라벨: outcome_5d 기반 (>1% = BUY=1, <-1% = SELL=2, else HOLD=0)
            if e.outcome_5d_pct and e.outcome_5d_pct > 1:
                labels.append(1)  # BUY was correct
            elif e.outcome_5d_pct and e.outcome_5d_pct < -1:
                labels.append(2)  # SELL was correct
            else:
                labels.append(0)  # HOLD

        return features, labels

    def get_similar_experiences(self, indicators: dict, top_k: int = 5) -> list[dict]:
        """현재와 유사한 과거 경험을 찾는다 (단순 거리 기반)."""
        session = self.Session()
        exps = (
            session.query(Experience)
            .filter(Experience.was_correct.isnot(None))
            .all()
        )
        session.close()

        if not exps:
            return []

        rsi = indicators.get("rsi_14", 50)
        macd_h = indicators.get("macd_histogram", 0)
        bb = indicators.get("bb_pct_b", 0.5)

        scored = []
        for e in exps:
            dist = (
                ((e.rsi_14 or 50) - rsi) ** 2 / 2500  # RSI 정규화
                + ((e.macd_histogram or 0) - macd_h) ** 2
                + ((e.bb_pct_b or 0.5) - bb) ** 2
            )
            scored.append((dist, e))

        scored.sort(key=lambda x: x[0])

        results = []
        for dist, e in scored[:top_k]:
            results.append({
                "ticker": e.ticker,
                "date": str(e.timestamp),
                "decision": e.decision,
                "outcome_5d": f"{e.outcome_5d_pct:+.1f}%" if e.outcome_5d_pct else "N/A",
                "was_correct": bool(e.was_correct),
                "rsi": e.rsi_14,
                "similarity": round(1 / (1 + dist), 3),
            })

        return results

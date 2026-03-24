"""자동 학습 파이프라인. 주 1회 실행하여 모델을 갱신한다."""

import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

from twin.feature_store import FeatureStore
from twin.trainer import TwinTrainer
from twin.profile import AgentProfile

log = logging.getLogger(__name__)


def update_outcomes():
    """미확인 경험의 결과를 업데이트한다."""
    from data.collector import DataCollector
    from core.models import MarketType

    store = FeatureStore()
    session = store.Session()
    from twin.feature_store import Experience
    from datetime import datetime, timedelta

    # 5일 이상 지난 미확인 경험
    cutoff = datetime.now() - timedelta(days=5)
    pending = (
        session.query(Experience)
        .filter(Experience.was_correct.is_(None))
        .filter(Experience.timestamp < cutoff)
        .all()
    )

    if not pending:
        print("업데이트할 경험 없음.")
        session.close()
        return

    collector = DataCollector()
    updated = 0

    for exp in pending:
        try:
            mkt = MarketType.KR if exp.market == "KR" else MarketType.US
            df = collector.get_price_history(exp.ticker, mkt, days=30)
            close = df["Close"].squeeze() if hasattr(df["Close"], "squeeze") else df["Close"]

            # 판단 시점 이후 5일/20일 가격
            current_price = float(close.iloc[-1])
            store.update_outcome(exp.id, price_after_5d=current_price)
            updated += 1
        except Exception as e:
            log.warning(f"결과 업데이트 실패 ({exp.ticker}): {e}")

    session.close()
    print(f"결과 업데이트: {updated}건")


def train_model():
    """ML 모델 학습."""
    trainer = TwinTrainer()
    result = trainer.train(min_samples=20)
    print(f"학습 결과: {result}")
    return result


def update_profiles():
    """에이전트 프로파일 갱신."""
    for name in ["analyst", "risk", "data"]:
        profile = AgentProfile(name)
        profile.update_from_experiences()
        print(f"프로파일 갱신: {name} → 승률 {profile.data.get('win_rate', 0):.1%}")


def run_full_pipeline():
    """전체 학습 파이프라인."""
    print("=" * 50)
    print("  LLM Twin 학습 파이프라인")
    print("=" * 50)

    print("\n[1/3] 결과 업데이트...")
    update_outcomes()

    print("\n[2/3] ML 모델 학습...")
    train_model()

    print("\n[3/3] 에이전트 프로파일 갱신...")
    update_profiles()

    print("\n완료.")


if __name__ == "__main__":
    run_full_pipeline()

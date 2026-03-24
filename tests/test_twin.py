"""LLM Twin 시스템 테스트."""

import json
import pytest
from pathlib import Path

from twin.feature_store import FeatureStore, Experience


class TestFeatureStore:
    """Feature Store 테스트."""

    def setup_method(self):
        """인메모리 대신 임시 DB 사용."""
        import tempfile
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()

        import twin.feature_store as fs
        self._orig_path = fs.DB_PATH
        fs.DB_PATH = Path(self.tmp.name)
        self.store = FeatureStore()

    def teardown_method(self):
        import twin.feature_store as fs
        fs.DB_PATH = self._orig_path
        try:
            Path(self.tmp.name).unlink(missing_ok=True)
        except PermissionError:
            pass  # Windows 파일 잠금

    def test_save_experience(self):
        """경험 저장."""
        exp_id = self.store.save_experience(
            ticker="AAPL",
            indicators={"rsi_14": 42, "macd_histogram": -0.7, "bb_pct_b": 0.31, "current_price": 252, "atr_20": 5.6, "trend_short": "sideways", "trend_medium": "down", "volume": 7000000, "avg_volume_20d": 40000000},
            decision="HOLD",
            confidence=0.6,
        )
        assert exp_id > 0

    def test_update_outcome(self):
        """결과 업데이트."""
        exp_id = self.store.save_experience(
            ticker="AAPL",
            indicators={"rsi_14": 35, "current_price": 250, "macd_histogram": 0.5, "bb_pct_b": 0.2, "atr_20": 5, "trend_short": "down", "trend_medium": "down", "volume": 5000000, "avg_volume_20d": 40000000},
            decision="BUY",
            confidence=0.75,
        )

        self.store.update_outcome(exp_id, price_after_5d=260)

        session = self.store.Session()
        exp = session.query(Experience).filter_by(id=exp_id).first()
        assert exp.outcome_5d_pct == 4.0  # (260-250)/250 * 100
        assert exp.was_correct == 1  # BUY + 상승 = 정답
        session.close()

    def test_update_outcome_wrong(self):
        """잘못된 판단 라벨링."""
        exp_id = self.store.save_experience(
            ticker="MSFT",
            indicators={"rsi_14": 35, "current_price": 400, "macd_histogram": 0.5, "bb_pct_b": 0.2, "atr_20": 5, "trend_short": "down", "trend_medium": "down", "volume": 5000000, "avg_volume_20d": 40000000},
            decision="BUY",
            confidence=0.7,
        )

        self.store.update_outcome(exp_id, price_after_5d=390)  # 하락

        session = self.store.Session()
        exp = session.query(Experience).filter_by(id=exp_id).first()
        assert exp.outcome_5d_pct == -2.5
        assert exp.was_correct == 0  # BUY + 하락 = 오답
        session.close()

    def test_get_training_data_insufficient(self):
        """데이터 부족 시 None 반환."""
        features, labels = self.store.get_training_data(min_samples=20)
        assert features is None

    def test_get_similar_experiences(self):
        """유사 사례 검색."""
        # 경험 저장 + 라벨링
        for rsi in [30, 35, 40, 70, 75]:
            exp_id = self.store.save_experience(
                ticker="AAPL",
                indicators={"rsi_14": rsi, "macd_histogram": 0.1, "bb_pct_b": 0.3, "current_price": 250, "atr_20": 5, "trend_short": "down", "volume": 5000000, "avg_volume_20d": 40000000},
                decision="BUY" if rsi < 50 else "SELL",
                confidence=0.7,
            )
            self.store.update_outcome(exp_id, price_after_5d=255 if rsi < 50 else 245)

        similar = self.store.get_similar_experiences({"rsi_14": 33, "macd_histogram": 0.1, "bb_pct_b": 0.3}, top_k=3)
        assert len(similar) <= 3
        # 가장 유사한 것은 RSI 30 또는 35
        assert similar[0]["rsi"] in [30, 35]


class TestTrainer:
    """ML 학습 테스트."""

    def setup_method(self):
        import tempfile
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()

        import twin.feature_store as fs
        self._orig_path = fs.DB_PATH
        fs.DB_PATH = Path(self.tmp.name)

    def teardown_method(self):
        import twin.feature_store as fs
        fs.DB_PATH = self._orig_path
        try:
            Path(self.tmp.name).unlink(missing_ok=True)
        except PermissionError:
            pass  # Windows 파일 잠금

    def test_train_insufficient_data(self):
        """데이터 부족 시 SKIP."""
        from twin.trainer import TwinTrainer
        trainer = TwinTrainer()
        result = trainer.train(min_samples=20)
        assert result["status"] == "SKIP"

    def test_train_with_data(self):
        """충분한 데이터로 학습."""
        from twin.trainer import TwinTrainer

        store = FeatureStore()
        # 25개 경험 생성
        for i in range(25):
            rsi = 20 + i * 3
            decision = "BUY" if rsi < 40 else ("SELL" if rsi > 60 else "HOLD")
            exp_id = store.save_experience(
                ticker="TEST",
                indicators={"rsi_14": rsi, "macd_histogram": (50 - rsi) / 50, "bb_pct_b": rsi / 100, "current_price": 100, "atr_20": 3, "trend_short": "up" if rsi < 40 else "down", "trend_medium": "up" if rsi < 40 else "down", "volume": 1000000, "avg_volume_20d": 1000000},
                decision=decision,
                confidence=0.7,
            )
            price_after = 105 if rsi < 40 else (95 if rsi > 60 else 100)
            store.update_outcome(exp_id, price_after_5d=price_after)

        trainer = TwinTrainer()
        result = trainer.train(min_samples=20)
        assert result["status"] == "TRAINED"
        assert result["samples"] == 25
        assert result["train_accuracy"] > 0.3  # 최소 정확도

    def test_predict_no_model(self):
        """모델 없을 때 예측."""
        from twin.trainer import TwinTrainer, MODEL_DIR
        # 모델 파일 임시 제거
        model_path = MODEL_DIR / "signal_model.pkl"
        existed = model_path.exists()
        if existed:
            model_path.rename(model_path.with_suffix(".bak"))
        try:
            trainer = TwinTrainer()
            trainer.model = None  # 캐시 초기화
            result = trainer.predict({"rsi_14": 42, "macd_histogram": -0.5})
            assert result["status"] == "NO_MODEL"
        finally:
            bak = model_path.with_suffix(".bak")
            if bak.exists():
                bak.rename(model_path)


class TestProfile:
    """에이전트 프로파일 테스트."""

    def setup_method(self):
        import tempfile
        self.tmp_dir = tempfile.mkdtemp()

        import twin.profile as prof
        self._orig_dir = prof.PROFILE_DIR
        prof.PROFILE_DIR = Path(self.tmp_dir)

    def teardown_method(self):
        import twin.profile as prof
        prof.PROFILE_DIR = self._orig_dir
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_default_profile(self):
        """기본 프로파일 생성."""
        from twin.profile import AgentProfile
        p = AgentProfile("test_agent")
        assert p.data["total_decisions"] == 0
        assert p.data["win_rate"] == 0

    def test_prompt_context_empty(self):
        """경험 없으면 빈 컨텍스트."""
        from twin.profile import AgentProfile
        p = AgentProfile("test_agent")
        assert p.to_prompt_context() == ""

    def test_save_and_load(self):
        """프로파일 저장 + 로드."""
        from twin.profile import AgentProfile
        p = AgentProfile("test_agent")
        p.data["win_rate"] = 0.65
        p.data["total_decisions"] = 50
        p.save()

        p2 = AgentProfile("test_agent")
        assert p2.data["win_rate"] == 0.65
        assert p2.data["total_decisions"] == 50


class TestRegimeDetector:
    """시장 레짐 감지 테스트 (구조만 확인)."""

    def test_detect_returns_dict(self):
        """레짐 감지 결과가 올바른 구조인지."""
        from twin.data_pipeline import RegimeDetector
        # 실제 API 호출하므로 구조만 확인
        result = RegimeDetector().detect()
        assert "regime" in result
        if result["regime"] != "UNKNOWN":
            assert result["regime"] in ["BULL", "BEAR", "HIGH_VOL", "CRISIS", "NEUTRAL"]

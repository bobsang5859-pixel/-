"""Training Pipeline. 과거 경험으로 ML 모델을 학습한다."""

import json
import logging
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import cross_val_score

from twin.feature_store import FeatureStore

log = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).parent.parent / "twin" / "models"
MODEL_DIR.mkdir(exist_ok=True)


class TwinTrainer:
    """
    XGBoost/GradientBoosting 기반 학습.
    과거 지표 → 5일 후 수익률 방향 학습.
    """

    def __init__(self):
        self.store = FeatureStore()
        self.model = None
        self.feature_names = [
            "rsi_14", "macd_histogram", "bb_pct_b", "atr_20",
            "volume_ratio", "trend_short", "trend_medium",
            "ma_cross", "per", "roe",
        ]

    def train(self, min_samples: int = 20) -> dict:
        """학습 실행. 경험이 충분하면 모델 저장."""
        features, labels = self.store.get_training_data(min_samples)

        if features is None:
            return {"status": "SKIP", "reason": f"경험 부족 (최소 {min_samples}개 필요)"}

        X = np.array([[f[k] for k in self.feature_names] for f in features])
        y = np.array(labels)

        # GradientBoosting (scikit-learn 내장, XGBoost 대안)
        model = GradientBoostingClassifier(
            n_estimators=100,
            max_depth=3,
            learning_rate=0.1,
            random_state=42,
        )

        # Cross validation
        if len(X) >= 10:
            cv_scores = cross_val_score(model, X, y, cv=min(5, len(X) // 2), scoring="accuracy")
            cv_mean = cv_scores.mean()
        else:
            cv_mean = 0.0

        # 전체 학습
        model.fit(X, y)
        train_acc = accuracy_score(y, model.predict(X))

        # 모델 저장
        model_path = MODEL_DIR / "signal_model.pkl"
        meta_path = MODEL_DIR / "model_meta.json"

        joblib.dump(model, model_path)

        meta = {
            "trained_at": datetime.now().isoformat(),
            "samples": len(X),
            "train_accuracy": round(train_acc, 4),
            "cv_accuracy": round(cv_mean, 4),
            "feature_names": self.feature_names,
            "label_map": {"0": "HOLD", "1": "BUY", "2": "SELL"},
            "feature_importance": {
                name: round(imp, 4)
                for name, imp in zip(self.feature_names, model.feature_importances_)
            },
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        self.model = model
        log.info(
            f"[Trainer] 학습 완료: {len(X)}건, "
            f"정확도={train_acc:.1%}, CV={cv_mean:.1%}"
        )

        return {
            "status": "TRAINED",
            "samples": len(X),
            "train_accuracy": round(train_acc, 4),
            "cv_accuracy": round(cv_mean, 4),
            "top_features": sorted(
                meta["feature_importance"].items(),
                key=lambda x: x[1], reverse=True
            )[:5],
        }

    def predict(self, indicators: dict) -> dict:
        """현재 지표로 예측."""
        if self.model is None:
            self.model = self._load_model()

        if self.model is None:
            return {"status": "NO_MODEL", "reason": "학습된 모델 없음"}

        x = np.array([[
            indicators.get("rsi_14", 50),
            indicators.get("macd_histogram", 0),
            indicators.get("bb_pct_b", 0.5),
            indicators.get("atr_20", 0),
            indicators.get("volume_ratio", 1),
            {"up": 1, "down": -1}.get(indicators.get("trend_short"), 0),
            {"up": 1, "down": -1}.get(indicators.get("trend_medium"), 0),
            {"golden": 1, "death": -1}.get(indicators.get("ma_cross"), 0),
            indicators.get("per", 20),
            indicators.get("roe", 0),
        ]])

        proba = self.model.predict_proba(x)[0]
        pred = self.model.predict(x)[0]

        label_map = {0: "HOLD", 1: "BUY", 2: "SELL"}

        return {
            "prediction": label_map.get(pred, "HOLD"),
            "probabilities": {
                "HOLD": round(float(proba[0]), 3) if len(proba) > 0 else 0,
                "BUY": round(float(proba[1]), 3) if len(proba) > 1 else 0,
                "SELL": round(float(proba[2]), 3) if len(proba) > 2 else 0,
            },
            "confidence": round(float(max(proba)), 3),
        }

    def _load_model(self):
        model_path = MODEL_DIR / "signal_model.pkl"
        if model_path.exists():
            return joblib.load(model_path)
        return None

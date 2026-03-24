"""에이전트 성향 프로파일. 경험에서 패턴을 추출하여 성향을 갱신한다."""

import json
import logging
from pathlib import Path

from twin.feature_store import FeatureStore

log = logging.getLogger(__name__)

PROFILE_DIR = Path(__file__).parent.parent / "twin" / "profiles"
PROFILE_DIR.mkdir(exist_ok=True)


class AgentProfile:
    """에이전트의 학습된 성향."""

    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self.store = FeatureStore()
        self.profile_path = PROFILE_DIR / f"{agent_name}.json"
        self.data = self._load()

    def _load(self) -> dict:
        if self.profile_path.exists():
            return json.loads(self.profile_path.read_text(encoding="utf-8"))
        return {
            "agent": self.agent_name,
            "total_decisions": 0,
            "correct_decisions": 0,
            "win_rate": 0,
            "strengths": [],
            "weaknesses": [],
            "preferred_rsi_range": [30, 70],
            "risk_tolerance": "medium",
            "notes": "",
        }

    def save(self):
        self.profile_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def update_from_experiences(self):
        """과거 경험을 분석하여 프로파일 갱신."""
        session = self.store.Session()
        from twin.feature_store import Experience

        exps = (
            session.query(Experience)
            .filter(Experience.agent_name == self.agent_name)
            .filter(Experience.was_correct.isnot(None))
            .all()
        )
        session.close()

        if not exps:
            return

        total = len(exps)
        correct = sum(1 for e in exps if e.was_correct)
        win_rate = correct / total if total > 0 else 0

        # RSI 구간별 정확도
        rsi_ranges = {"oversold(<30)": [], "neutral(30-70)": [], "overbought(>70)": []}
        for e in exps:
            rsi = e.rsi_14 or 50
            if rsi < 30:
                rsi_ranges["oversold(<30)"].append(e.was_correct)
            elif rsi > 70:
                rsi_ranges["overbought(>70)"].append(e.was_correct)
            else:
                rsi_ranges["neutral(30-70)"].append(e.was_correct)

        strengths = []
        weaknesses = []
        for label, results in rsi_ranges.items():
            if len(results) >= 3:
                acc = sum(results) / len(results)
                if acc >= 0.65:
                    strengths.append(f"{label} 정확도 {acc:.0%}")
                elif acc < 0.40:
                    weaknesses.append(f"{label} 정확도 {acc:.0%}")

        # 추세별 정확도
        trend_acc = {}
        for e in exps:
            t = e.trend_short or "sideways"
            if t not in trend_acc:
                trend_acc[t] = []
            trend_acc[t].append(e.was_correct)

        for trend, results in trend_acc.items():
            if len(results) >= 3:
                acc = sum(results) / len(results)
                if acc >= 0.65:
                    strengths.append(f"{trend} 추세 정확도 {acc:.0%}")
                elif acc < 0.40:
                    weaknesses.append(f"{trend} 추세 정확도 {acc:.0%}")

        self.data.update({
            "total_decisions": total,
            "correct_decisions": correct,
            "win_rate": round(win_rate, 3),
            "strengths": strengths,
            "weaknesses": weaknesses,
            "last_updated": str(__import__("datetime").datetime.now()),
        })
        self.save()
        log.info(f"[Profile] {self.agent_name} 갱신: 승률 {win_rate:.1%} ({total}건)")

    def to_prompt_context(self) -> str:
        """LLM 프롬프트에 주입할 성향 컨텍스트."""
        if self.data["total_decisions"] == 0:
            return ""

        lines = [
            f"당신의 과거 실적: {self.data['total_decisions']}건 판단, 승률 {self.data['win_rate']:.1%}",
        ]
        if self.data["strengths"]:
            lines.append(f"강점: {', '.join(self.data['strengths'])}")
        if self.data["weaknesses"]:
            lines.append(f"약점 (주의): {', '.join(self.data['weaknesses'])}")

        return "\n".join(lines)

"""긴급 정지 로직. Kill Switch."""

import json
import logging
from datetime import datetime
from pathlib import Path

from core.constants import EVENT_KILL_SWITCH
from core.exceptions import KillSwitchActivatedError

log = logging.getLogger(__name__)

KILL_SWITCH_FILE = Path(__file__).parent.parent / "logs" / "kill_switch.json"


class KillSwitch:
    """
    시스템 긴급 정지.
    - 일일 손실 한도 초과 시 자동 발동
    - 대시보드에서 수동 발동
    - 발동 상태는 파일에 영속화
    """

    def __init__(self, daily_loss_trigger_pct: float = 0.05):
        self.daily_loss_trigger_pct = daily_loss_trigger_pct
        KILL_SWITCH_FILE.parent.mkdir(parents=True, exist_ok=True)

    def is_active(self) -> bool:
        """Kill Switch가 활성화되어 있는지 확인."""
        if not KILL_SWITCH_FILE.exists():
            return False
        try:
            data = json.loads(KILL_SWITCH_FILE.read_text(encoding="utf-8"))
            return data.get("active", False)
        except Exception:
            return False

    def activate(self, reason: str) -> None:
        """Kill Switch 발동."""
        data = {
            "active": True,
            "reason": reason,
            "activated_at": datetime.now().isoformat(),
        }
        KILL_SWITCH_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        log.critical(f"KILL SWITCH 발동: {reason}")

    def deactivate(self) -> None:
        """Kill Switch 해제 (사람이 수동으로)."""
        if KILL_SWITCH_FILE.exists():
            KILL_SWITCH_FILE.unlink()
        log.warning("KILL SWITCH 해제됨")

    def check_daily_loss(self, daily_loss_pct: float) -> bool:
        """
        일일 손실률을 확인하고, 한도 초과 시 자동 발동.

        Returns:
            True if kill switch was triggered
        """
        if abs(daily_loss_pct) >= self.daily_loss_trigger_pct:
            self.activate(
                f"일일 손실 {daily_loss_pct:.1%} >= 한도 {self.daily_loss_trigger_pct:.0%}"
            )
            return True
        return False

    def ensure_safe(self) -> None:
        """Kill Switch 활성 상태면 예외를 발생시킨다."""
        if self.is_active():
            try:
                data = json.loads(KILL_SWITCH_FILE.read_text(encoding="utf-8"))
                reason = data.get("reason", "알 수 없음")
            except Exception:
                reason = "알 수 없음"
            raise KillSwitchActivatedError(
                f"Kill Switch 활성 상태. 사유: {reason}. 수동 해제 필요."
            )

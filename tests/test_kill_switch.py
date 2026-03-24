"""Kill Switch 테스트."""

import pytest

from core.exceptions import KillSwitchActivatedError
from risk.kill_switch import KILL_SWITCH_FILE, KillSwitch


class TestKillSwitch:
    def setup_method(self):
        """테스트 전 Kill Switch 파일 정리."""
        if KILL_SWITCH_FILE.exists():
            KILL_SWITCH_FILE.unlink()

    def teardown_method(self):
        """테스트 후 정리."""
        if KILL_SWITCH_FILE.exists():
            KILL_SWITCH_FILE.unlink()

    def test_initially_inactive(self):
        ks = KillSwitch()
        assert not ks.is_active()

    def test_activate_and_check(self):
        ks = KillSwitch()
        ks.activate("테스트")
        assert ks.is_active()

    def test_deactivate(self):
        ks = KillSwitch()
        ks.activate("테스트")
        ks.deactivate()
        assert not ks.is_active()

    def test_ensure_safe_raises_when_active(self):
        ks = KillSwitch()
        ks.activate("테스트")
        with pytest.raises(KillSwitchActivatedError):
            ks.ensure_safe()

    def test_ensure_safe_passes_when_inactive(self):
        ks = KillSwitch()
        ks.ensure_safe()  # 예외 없이 통과해야 함

    def test_daily_loss_triggers(self):
        ks = KillSwitch(daily_loss_trigger_pct=0.05)
        triggered = ks.check_daily_loss(0.06)
        assert triggered
        assert ks.is_active()

    def test_daily_loss_does_not_trigger(self):
        ks = KillSwitch(daily_loss_trigger_pct=0.05)
        triggered = ks.check_daily_loss(0.03)
        assert not triggered
        assert not ks.is_active()

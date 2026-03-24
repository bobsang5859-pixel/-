"""시스템 상태 확인 스크립트."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def main():
    checks = []

    # 1. 환경변수 확인
    required_keys = ["ANTHROPIC_API_KEY"]
    optional_keys = ["FMP_API_KEY", "DART_API_KEY", "TELEGRAM_BOT_TOKEN"]

    for key in required_keys:
        val = os.getenv(key, "")
        status = "OK" if val else "MISSING"
        checks.append(f"  [{status}] {key}")

    for key in optional_keys:
        val = os.getenv(key, "")
        status = "OK" if val else "SKIP"
        checks.append(f"  [{status}] {key} (optional)")

    # 2. DB 파일 확인
    db_path = Path(__file__).parent.parent / "data.db"
    checks.append(f"  [{'OK' if db_path.exists() else 'MISSING'}] Database: {db_path}")

    # 3. Kill Switch 상태
    from risk.kill_switch import KillSwitch
    ks = KillSwitch()
    ks_status = "ACTIVE (거래 중단됨)" if ks.is_active() else "OFF (정상)"
    checks.append(f"  [{ks_status}] Kill Switch")

    # 4. 의존성 확인
    deps = ["pandas", "pandas_ta", "yfinance", "anthropic", "sqlalchemy", "pydantic"]
    for dep in deps:
        try:
            __import__(dep)
            checks.append(f"  [OK] {dep}")
        except ImportError:
            checks.append(f"  [MISSING] {dep}")

    print("=== 시스템 상태 확인 ===")
    print("\n".join(checks))


if __name__ == "__main__":
    main()

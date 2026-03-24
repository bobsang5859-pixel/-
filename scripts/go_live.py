"""소액 실전 전환 사전 점검 스크립트."""

import io
import os
import sys
from pathlib import Path

# 한글 출력 인코딩 문제 해결
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()


def check_all() -> bool:
    """실전 전환 전 필수 체크리스트."""
    all_ok = True

    print("=" * 60)
    print("  소액 실전 전환 사전 점검")
    print("=" * 60)

    # 1. API 키
    print("\n[1] API 키 확인")
    keys = {
        "ANTHROPIC_API_KEY": ("필수", os.getenv("ANTHROPIC_API_KEY", "")),
        "KIS_APP_KEY": ("필수", os.getenv("KIS_APP_KEY", "")),
        "KIS_APP_SECRET": ("필수", os.getenv("KIS_APP_SECRET", "")),
        "KIS_ACCOUNT_NO": ("필수", os.getenv("KIS_ACCOUNT_NO", "")),
        "TELEGRAM_BOT_TOKEN": ("권장", os.getenv("TELEGRAM_BOT_TOKEN", "")),
        "TELEGRAM_CHAT_ID": ("권장", os.getenv("TELEGRAM_CHAT_ID", "")),
    }
    for key, (level, val) in keys.items():
        status = "OK" if val else ("MISSING" if level == "필수" else "SKIP")
        icon = "✓" if val else ("✗" if level == "필수" else "–")
        print(f"  {icon} {key} [{level}]: {'설정됨' if val else '미설정'}")
        if level == "필수" and not val:
            all_ok = False

    # 2. 테스트
    print("\n[2] 테스트 실행")
    import subprocess
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=no"],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent),
    )
    if result.returncode == 0:
        lines = result.stdout.strip().split("\n")
        print(f"  ✓ {lines[-1]}")
    else:
        print(f"  ✗ 테스트 실패!")
        print(f"    {result.stdout[-200:]}")
        all_ok = False

    # 3. Kill Switch
    print("\n[3] Kill Switch 상태")
    from risk.kill_switch import KillSwitch
    ks = KillSwitch()
    if ks.is_active():
        print("  ✗ Kill Switch 활성 상태! 해제 필요")
        all_ok = False
    else:
        print("  ✓ Kill Switch 비활성 (정상)")

    # 4. DB
    print("\n[4] 데이터베이스")
    db_path = Path(__file__).parent.parent / "data.db"
    if db_path.exists():
        size_mb = db_path.stat().st_size / 1024 / 1024
        print(f"  ✓ DB 존재 ({size_mb:.1f} MB)")
    else:
        print("  – DB 없음 (자동 생성됨)")

    # 5. .env가 .gitignore에 포함되는지
    print("\n[5] 보안 확인")
    gitignore = Path(__file__).parent.parent / ".gitignore"
    if gitignore.exists() and ".env" in gitignore.read_text():
        print("  ✓ .env가 .gitignore에 포함됨")
    else:
        print("  ✗ .env가 .gitignore에 없음! 키 유출 위험")
        all_ok = False

    # 6. KIS 연결 테스트
    print("\n[6] 한투 API 연결")
    kis_key = os.getenv("KIS_APP_KEY", "")
    if kis_key:
        try:
            from execution.broker_kis import KISBroker
            broker = KISBroker()
            balance = broker.get_balance()
            print(f"  ✓ 연결 성공 | 현금: {balance['cash']:,.0f}원 | 포지션: {len(balance['positions'])}개")
        except Exception as e:
            print(f"  ✗ 연결 실패: {e}")
            all_ok = False
    else:
        print("  – KIS 키 미설정 (건너뜀)")

    # 결과
    print(f"\n{'=' * 60}")
    if all_ok:
        print("  ✓ 모든 검증 통과. 실전 전환 가능합니다.")
        print()
        print("  실행 방법:")
        print("    python main.py           # 1회 분석")
        print("    python main.py --schedule # 자동 스케줄")
    else:
        print("  ✗ 일부 항목 미통과. 위의 문제를 해결한 후 다시 실행하세요.")
    print("=" * 60)

    return all_ok


if __name__ == "__main__":
    check_all()

"""DB 초기화 스크립트."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from storage.database import Database


def main():
    db = Database()
    db.create_tables()
    print("데이터베이스 테이블 생성 완료.")


if __name__ == "__main__":
    main()

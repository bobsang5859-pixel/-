"""관심 종목 초기 설정."""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent.parent))

from storage.database import Database
from storage.models_db import Watchlist


def main():
    config_path = Path(__file__).parent.parent / "config" / "watchlist.yaml"
    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    db = Database()
    db.create_tables()
    session = db.get_session()

    count = 0
    for stock in config.get("kr_stocks", []):
        existing = session.query(Watchlist).filter_by(ticker=stock["ticker"]).first()
        if not existing:
            session.add(Watchlist(
                ticker=stock["ticker"],
                market="KR",
                name=stock.get("name", ""),
                sector=stock.get("sector", ""),
            ))
            count += 1

    for stock in config.get("us_stocks", []):
        existing = session.query(Watchlist).filter_by(ticker=stock["ticker"]).first()
        if not existing:
            session.add(Watchlist(
                ticker=stock["ticker"],
                market="US",
                name=stock.get("name", ""),
                sector=stock.get("sector", ""),
            ))
            count += 1

    session.commit()
    session.close()
    print(f"관심 종목 {count}개 추가 완료.")


if __name__ == "__main__":
    main()

"""DB 연결 & 테이블 생성. Phase 1: SQLite."""

import logging
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from storage.models_db import Base

log = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(__file__).parent.parent / "data.db"


class Database:
    """SQLite/PostgreSQL 데이터베이스 관리."""

    def __init__(self, url: str | None = None):
        if url is None:
            url = f"sqlite:///{DEFAULT_DB_PATH}"
        self.engine = create_engine(url, echo=False)
        self.SessionLocal = sessionmaker(bind=self.engine)

    def create_tables(self) -> None:
        """모든 테이블 생성."""
        Base.metadata.create_all(self.engine)
        log.info("데이터베이스 테이블 생성 완료")

    def get_session(self) -> Session:
        """새 세션 반환."""
        return self.SessionLocal()

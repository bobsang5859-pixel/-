"""데이터 캐싱. 불필요한 API 호출을 줄인다."""

import hashlib
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).parent.parent / "logs" / ".cache"


class DataCache:
    """간단한 파일 기반 캐시. Phase 1에서는 DB 대신 사용."""

    def __init__(self, ttl_hours: int = 12):
        self.ttl = timedelta(hours=ttl_hours)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> dict | None:
        path = self._path(key)
        if not path.exists():
            return None

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cached_at = datetime.fromisoformat(data["_cached_at"])
            if datetime.now() - cached_at > self.ttl:
                path.unlink()
                return None
            return data["value"]
        except Exception:
            return None

    def set(self, key: str, value: dict) -> None:
        path = self._path(key)
        data = {"_cached_at": datetime.now().isoformat(), "value": value}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def _path(self, key: str) -> Path:
        h = hashlib.md5(key.encode()).hexdigest()
        return CACHE_DIR / f"{h}.json"

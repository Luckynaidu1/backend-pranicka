from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db

router = APIRouter(tags=["health"])


def _redis_ok(redis_url: str) -> bool:
    if not redis_url.strip():
        return False
    try:
        import redis

        client = redis.from_url(redis_url, socket_connect_timeout=0.5)
        return client.ping()
    except Exception:
        return False


@router.get("/health")
def health(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    postgres = False
    try:
        db.execute(text("select 1"))
        postgres = True
    except Exception:
        postgres = False
    return {
        "status": "ok",
        "postgres": postgres,
        "redis": _redis_ok(settings.REDIS_URL),
    }
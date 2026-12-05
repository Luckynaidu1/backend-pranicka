"""Mount versioned API routers (/v1 and /api/v1)."""
from __future__ import annotations

from typing import Iterable

from fastapi import APIRouter, FastAPI


def mount_versioned(app: FastAPI, routers: Iterable[APIRouter], *, tags_prefix: str = "") -> None:
    for prefix in ("/v1", "/api/v1"):
        for router in routers:
            app.include_router(router, prefix=prefix)
"""Structured logging helper."""
from __future__ import annotations

import logging
import sys
from contextvars import ContextVar
from typing import Optional

from app.core.config import get_settings

_request_id_ctx: ContextVar[Optional[str]] = ContextVar("request_id", default=None)


def set_request_id(request_id: str):
    return _request_id_ctx.set(request_id)


def get_request_id() -> str:
    return _request_id_ctx.get() or "-"


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()  # type: ignore[attr-defined]
        return True


def configure_logging() -> None:
    settings = get_settings()
    level = logging.DEBUG if not settings.is_production else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] [rid=%(request_id)s] %(message)s",
        stream=sys.stdout,
        force=True,
    )
    for logger_name in ("uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(logger_name).handlers:
            if hasattr(handler, "setStream"):
                handler.setStream(sys.stdout)
    root = logging.getLogger()
    for handler in root.handlers:
        handler.addFilter(RequestIdFilter())
    if not settings.is_production:
        logging.getLogger("app").debug("logging configured (development)")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
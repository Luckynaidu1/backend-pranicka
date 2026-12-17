from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

from app.core.config import Settings


def _hostname_allowed(host: str) -> bool:
    lower = host.lower()
    if lower in ("localhost", "127.0.0.1", "0.0.0.0"):
        return True
    if lower.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except ValueError:
        pass
    return bool(re.fullmatch(r"[\w.-]+", lower))


def resolve_app_origin(settings: Settings, *, app_origin: str | None, product: str) -> str:
    """Password-reset and email links — prefer client LAN URL when allowed."""
    default = settings.product_app_url_for_segment(product).rstrip("/")
    raw = (app_origin or "").strip().rstrip("/")
    if not raw:
        return default

    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return default
    origin = f"{parsed.scheme}://{parsed.netloc}"

    allowed = {o.rstrip("/") for o in settings.cors_origin_list}
    allowed.add(default)
    if origin in allowed:
        return origin

    host = parsed.hostname or ""
    if _hostname_allowed(host):
        return origin

    return default
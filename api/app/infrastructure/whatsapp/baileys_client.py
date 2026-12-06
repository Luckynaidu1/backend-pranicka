from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings
from app.infrastructure.whatsapp.baileys_runner import bridge_base_url, ensure_baileys_bridge


def _session_q(property_id: str) -> str:
    pid = (property_id or "default").strip() or "default"
    return quote(pid, safe="")


def fetch_baileys_status(settings: Settings, property_id: str) -> dict[str, Any]:
    ensure_baileys_bridge(settings)
    base = bridge_base_url(settings)
    r = httpx.get(f"{base}/status?session={_session_q(property_id)}", timeout=10.0)
    r.raise_for_status()
    return r.json()


def relink_baileys(settings: Settings, property_id: str) -> dict[str, Any]:
    ensure_baileys_bridge(settings)
    base = bridge_base_url(settings)
    r = httpx.post(
        f"{base}/relink?session={_session_q(property_id)}",
        json={"session": property_id},
        timeout=90.0,
    )
    r.raise_for_status()
    return r.json()


def logout_baileys(settings: Settings, property_id: str) -> dict[str, Any]:
    ensure_baileys_bridge(settings)
    base = bridge_base_url(settings)
    r = httpx.post(
        f"{base}/logout?session={_session_q(property_id)}",
        json={"session": property_id},
        timeout=30.0,
    )
    r.raise_for_status()
    return r.json()


def send_baileys_message(settings: Settings, property_id: str, to: str, message: str) -> dict[str, Any]:
    ensure_baileys_bridge(settings)
    base = bridge_base_url(settings)
    r = httpx.post(
        f"{base}/send?session={_session_q(property_id)}",
        json={"to": to, "message": message, "session": property_id},
        timeout=60.0,
    )
    if r.status_code >= 400:
        payload = r.json() if r.content else {}
        err = payload.get("error") if isinstance(payload, dict) else None
        raise ValueError(err or f"Baileys send failed ({r.status_code})")
    return r.json()
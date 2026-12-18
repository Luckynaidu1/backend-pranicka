from __future__ import annotations

import re
from typing import Any

import httpx

from app.core.config import Settings
from app.infrastructure.whatsapp.baileys_client import (
    fetch_baileys_status,
    logout_baileys,
    relink_baileys,
    send_baileys_image,
    send_baileys_message,
)


def normalize_whatsapp_recipient(to: str) -> str:
    digits = re.sub(r"\D", "", to or "")
    return digits


def get_whatsapp_status(settings: Settings, property_id: str | None = None) -> dict[str, Any]:
    provider = (getattr(settings, "WHATSAPP_PROVIDER", None) or "none").lower()
    if provider == "cloud":
        configured = bool(settings.WHATSAPP_ACCESS_TOKEN.strip() and settings.WHATSAPP_PHONE_NUMBER_ID.strip())
        return {
            "provider": "cloud",
            "connected": configured,
            "needsQr": False,
            "phase": "open" if configured else "idle",
        }
    if provider == "baileys":
        pid = (property_id or "").strip()
        if not pid:
            return {
                "provider": "baileys",
                "connected": False,
                "needsQr": True,
                "phase": "idle",
                "message": "property_id required for per-branch WhatsApp",
            }
        try:
            return fetch_baileys_status(settings, pid)
        except Exception as exc:
            return {
                "provider": "baileys",
                "connected": False,
                "needsQr": True,
                "phase": "idle",
                "message": str(exc),
            }
    return {"provider": "none", "connected": False, "needsQr": False, "phase": "idle"}


def relink_whatsapp(settings: Settings, property_id: str | None = None) -> dict[str, Any]:
    provider = (settings.WHATSAPP_PROVIDER or "none").lower()
    if provider == "baileys":
        pid = (property_id or "").strip()
        if not pid:
            raise ValueError("property_id required for per-branch WhatsApp relink")
        return relink_baileys(settings, pid)
    return get_whatsapp_status(settings, property_id)


def logout_whatsapp(settings: Settings, property_id: str | None = None) -> dict[str, Any]:
    provider = (settings.WHATSAPP_PROVIDER or "none").lower()
    if provider == "baileys":
        pid = (property_id or "").strip()
        if not pid:
            raise ValueError("property_id required for per-branch WhatsApp logout")
        return logout_baileys(settings, pid)
    return get_whatsapp_status(settings, property_id)


def send_whatsapp_text(
    settings: Settings,
    to: str,
    message: str,
    *,
    property_id: str | None = None,
) -> dict[str, Any]:
    recipient = normalize_whatsapp_recipient(to)
    if not recipient:
        raise ValueError("Invalid WhatsApp number")

    provider = (getattr(settings, "WHATSAPP_PROVIDER", None) or "none").lower()
    if provider == "baileys":
        pid = (property_id or "").strip()
        if not pid:
            raise ValueError("property_id required to send WhatsApp for this branch")
        result = send_baileys_message(settings, pid, to, message)
        return {"sent": True, "messageId": result.get("messageId"), "mode": "baileys"}

    if provider != "cloud":
        raise ValueError(
            "WhatsApp is not configured. Set WHATSAPP_PROVIDER=cloud or baileys in platform-api/.env"
        )

    token = settings.WHATSAPP_ACCESS_TOKEN.strip()
    phone_number_id = settings.WHATSAPP_PHONE_NUMBER_ID.strip()
    if not token or not phone_number_id:
        raise ValueError("WhatsApp Business API is not configured on the server")

    version = settings.WHATSAPP_GRAPH_VERSION.lstrip("/")
    url = f"https://graph.facebook.com/{version}/{phone_number_id}/messages"
    with httpx.Client(timeout=30.0) as client:
        res = client.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "messaging_product": "whatsapp",
                "to": recipient,
                "type": "text",
                "text": {"preview_url": True, "body": message},
            },
        )
    payload = res.json() if res.content else {}
    if res.status_code >= 400:
        err = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise ValueError(err.get("message") or f"WhatsApp send failed ({res.status_code})")
    msg_id = None
    if isinstance(payload, dict):
        msgs = payload.get("messages") or []
        if msgs and isinstance(msgs[0], dict):
            msg_id = msgs[0].get("id")
    return {"sent": True, "messageId": msg_id, "mode": "cloud_api"}


def classify_whatsapp_send_failure(exc: BaseException, settings: Settings | None = None) -> str:
    from app.domains.hotel.services.errors import HotelValidationError

    if isinstance(exc, HotelValidationError):
        return "invalid_phone"
    msg = str(exc).lower()
    if "invalid whatsapp" in msg or "valid whatsapp" in msg:
        return "invalid_phone"
    provider = ((getattr(settings, "WHATSAPP_PROVIDER", None) if settings else None) or "none").lower()
    if provider in ("none", "") or "not configured" in msg:
        return "whatsapp_not_configured"
    if provider == "baileys" and (
        "not connected" in msg
        or "scan" in msg
        or "qr" in msg
        or "relink" in msg
        or "baileys" in msg
        or "session" in msg
    ):
        return "branch_not_linked"
    return "send_failed"


def send_whatsapp_image(settings: Settings, to: str, image: bytes, *, property_id: str) -> dict[str, Any]:
    recipient = normalize_whatsapp_recipient(to)
    if not recipient:
        raise ValueError("Invalid WhatsApp number")
    if len(image) > 5_000_000:
        raise ValueError("The bill image exceeds WhatsApp's 5 MB limit.")

    if settings.WHATSAPP_DEV_MOCK:
        return {"sent": True, "messageId": "dev-mock", "mode": "mock"}

    provider = (settings.WHATSAPP_PROVIDER or "none").lower()
    if provider == "baileys":
        result = send_baileys_image(settings, property_id, to, image)
        return {"sent": True, "messageId": result["messageId"], "mode": "baileys"}
    if provider != "cloud":
        raise ValueError("WhatsApp is not configured for this hotel.")
    token, phone_number_id = settings.WHATSAPP_ACCESS_TOKEN.strip(), settings.WHATSAPP_PHONE_NUMBER_ID.strip()
    if not token or not phone_number_id:
        raise ValueError("WhatsApp Business API is not configured on the server")

    version = settings.WHATSAPP_GRAPH_VERSION.lstrip("/")
    url = f"https://graph.facebook.com/{version}/{phone_number_id}"
    with httpx.Client(timeout=30.0, headers={"Authorization": f"Bearer {token}"}) as client:
        media = _image_api_result(client.post(
            f"{url}/media",
            data={"messaging_product": "whatsapp"},
            files={"file": ("stay-bill.png", image, "image/png")},
        ))
        if not media.get("id"):
            raise ValueError("WhatsApp did not accept the image upload.")
        payload = _image_api_result(client.post(
            f"{url}/messages",
            json={"messaging_product": "whatsapp", "to": recipient, "type": "image", "image": {"id": media["id"]}},
        ))
    messages = payload.get("messages") or []
    if not messages or not isinstance(messages[0], dict) or not messages[0].get("id"):
        raise ValueError("WhatsApp did not accept the image.")
    return {"sent": True, "messageId": messages[0]["id"], "mode": "cloud_api"}


def _image_api_result(response: httpx.Response) -> dict[str, Any]:
    payload = response.json() if response.content else {}
    if response.is_error:
        error = payload.get("error") if isinstance(payload, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        raise ValueError(message or f"WhatsApp image request failed ({response.status_code})")
    if not isinstance(payload, dict):
        raise ValueError("WhatsApp returned an invalid image response.")
    return payload

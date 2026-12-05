"""Application-layer AES-256-GCM envelopes for JSON API bodies (defense in depth over TLS)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any, Optional

import jwt
from fastapi import HTTPException

from app.core.config import Settings

ENC_HEADER = "x-pranicka-payload-enc"
ENC_VERSION = "v1"
ENC_MEDIA = "application/vnd.pranicka.enc.v1+json"


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + pad)


def derive_payload_key(
    settings: Settings,
    *,
    sub: str,
    org: str,
    product: str,
    audience: str = "",
) -> bytes:
    msg = f"payload-v1|{product}|{org}|{sub}|{audience}"
    return hmac.new(settings.JWT_ACCESS_SECRET.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).digest()


def issue_payload_encryption_key_b64(
    settings: Settings,
    *,
    sub: str,
    org: str,
    product: str,
    audience: str = "",
) -> str:
    return _b64e(derive_payload_key(settings, sub=sub, org=org, product=product, audience=audience))


def app_bootstrap_key(settings: Settings) -> Optional[bytes]:
    raw = (settings.PAYLOAD_ENCRYPTION_APP_KEY or "").strip()
    if not raw:
        return None
    try:
        key = _b64d(raw)
    except Exception:
        key = raw.encode("utf-8")
    if len(key) < 32:
        key = hashlib.sha256(key).digest()
    return key[:32]


def encrypt_bytes(key: bytes, plaintext: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, plaintext, None)
    envelope = {"v": 1, "iv": _b64e(iv), "ct": _b64e(ct)}
    return json.dumps(envelope, separators=(",", ":")).encode("utf-8")


def decrypt_bytes(key: bytes, payload: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        envelope = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid encrypted envelope") from exc
    if envelope.get("v") != 1:
        raise ValueError("Unsupported encryption version")
    iv = _b64d(str(envelope.get("iv") or ""))
    ct = _b64d(str(envelope.get("ct") or ""))
    return AESGCM(key).decrypt(iv, ct, None)


def encrypt_json(key: bytes, data: Any) -> bytes:
    return encrypt_bytes(key, json.dumps(data, separators=(",", ":"), default=str).encode("utf-8"))


def decrypt_json(key: bytes, payload: bytes) -> Any:
    return json.loads(decrypt_bytes(key, payload).decode("utf-8"))


def resolve_key_from_authorization(settings: Settings, authorization: str) -> Optional[bytes]:
    if not authorization.startswith("Bearer "):
        return None
    token = authorization[7:].strip()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_ACCESS_SECRET,
            algorithms=["HS256"],
            options={"verify_aud": False, "require": ["exp", "sub", "org"]},
            issuer="platform-api",
        )
    except jwt.PyJWTError:
        return None
    sub = str(payload.get("sub") or "")
    org = str(payload.get("org") or "")
    product = str(payload.get("product") or "hotel")
    aud = payload.get("aud")
    aud_str = aud if isinstance(aud, str) else (aud[0] if isinstance(aud, list) and aud else "")
    audience = "hotel-food-guest" if aud_str == "hotel-food-guest" else ""
    if not sub or not org:
        return None
    return derive_payload_key(settings, sub=sub, org=org, product=product, audience=audience)


def maybe_attach_payload_key(
    settings: Settings,
    body: dict[str, Any],
    *,
    sub: str,
    org: str,
    product: str,
    audience: str = "",
) -> dict[str, Any]:
    if not settings.payload_encryption_active:
        return body
    out = dict(body)
    out["payloadEncryptionKey"] = issue_payload_encryption_key_b64(
        settings, sub=sub, org=org, product=product, audience=audience
    )
    return out


def encryption_applies_to_path(path: str) -> bool:
    if path.startswith("/v1/products/hotel"):
        return True
    if path in ("/v1/auth/login", "/v1/auth/refresh"):
        return True
    if path.startswith("/v1/public/hotel/food-sessions"):
        return True
    return False


def encryption_skipped(path: str, content_type: str) -> bool:
    if path in ("/v1/health", "/v1/ready", "/health", "/ready"):
        return True
    if path.endswith("/razorpay/webhook"):
        return True
    if path.endswith("/openapi.json") or path.startswith("/docs"):
        return True
    if "multipart/form-data" in content_type.lower():
        return True
    return False


def resolve_request_key(settings: Settings, authorization: str, *, bootstrap_ok: bool) -> Optional[bytes]:
    key = resolve_key_from_authorization(settings, authorization)
    if key:
        return key
    if bootstrap_ok:
        return app_bootstrap_key(settings)
    return None


def require_encryption_or_pass(settings: Settings, enc_header: Optional[str], path: str) -> None:
    if not settings.PAYLOAD_ENCRYPTION_REQUIRED:
        return
    if not encryption_applies_to_path(path):
        return
    if encryption_skipped(path, ""):
        return
    if enc_header != ENC_VERSION:
        raise HTTPException(status_code=400, detail="Encrypted payload required (X-Pranicka-Payload-Enc: v1)")
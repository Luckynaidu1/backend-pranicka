"""Decrypt incoming JSON bodies and encrypt JSON responses when the app requests it."""
from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.core.crypto.payload_encryption import (
    ENC_HEADER,
    ENC_MEDIA,
    ENC_VERSION,
    decrypt_bytes,
    encrypt_bytes,
    encryption_applies_to_path,
    encryption_skipped,
    resolve_request_key,
    require_encryption_or_pass,
)


def _bootstrap_ok(path: str) -> bool:
    return (
        path in ("/v1/auth/login", "/v1/auth/refresh")
        or path.startswith("/v1/public/hotel/food-sessions")
        or path.endswith("/employees/login")
    )


class PayloadEncryptionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        if not settings.payload_encryption_active:
            return await call_next(request)

        path = request.url.path
        content_type = request.headers.get("content-type", "")
        if encryption_skipped(path, content_type) or not encryption_applies_to_path(path):
            return await call_next(request)

        enc_header = request.headers.get(ENC_HEADER)
        require_encryption_or_pass(settings, enc_header, path)

        auth = request.headers.get("authorization", "")
        key = resolve_request_key(settings, auth, bootstrap_ok=_bootstrap_ok(path))

        body = await request.body()
        use_enc = enc_header == ENC_VERSION and key is not None

        if use_enc and body and request.method in ("POST", "PUT", "PATCH"):
            try:
                plain = decrypt_bytes(key, body)
            except ValueError:
                return Response(status_code=400, content="Invalid encrypted payload")
            except Exception:
                return Response(status_code=400, content="Could not decrypt payload")

            async def receive():
                return {"type": "http.request", "body": plain, "more_body": False}

            request = Request(request.scope, receive)

        response = await call_next(request)

        if not use_enc or not key:
            return response

        ctype = response.headers.get("content-type", "")
        if "application/json" not in ctype and ENC_MEDIA not in ctype:
            return response

        chunks: list[bytes] = []
        async for part in response.body_iterator:
            chunks.append(part)
        raw = b"".join(chunks)
        if not raw:
            return response

        try:
            encrypted = encrypt_bytes(key, raw)
        except Exception:
            return response

        headers = dict(response.headers)
        headers["content-type"] = ENC_MEDIA
        headers.pop("content-length", None)
        return Response(
            content=encrypted,
            status_code=response.status_code,
            headers=headers,
            media_type=ENC_MEDIA,
        )
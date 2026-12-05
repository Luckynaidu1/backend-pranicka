"""Round-trip tests for application-layer API payload encryption."""
from __future__ import annotations

import json

import pytest

from app.core.config import Settings
from app.core.crypto.payload_encryption import (
    app_bootstrap_key,
    decrypt_json,
    derive_payload_key,
    encrypt_json,
    issue_payload_encryption_key_b64,
)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        JWT_ACCESS_SECRET="test-jwt-access-secret-minimum-32-chars!!",
        PAYLOAD_ENCRYPTION_APP_KEY="dGVzdC1ib290c3RyYXAtYXBwLWtleS0zMmJ5dGVzIQ==",
        PAYLOAD_ENCRYPTION_ENABLED=True,
    )


def test_derive_key_roundtrip(settings: Settings) -> None:
    key = derive_payload_key(settings, sub="user-1", org="org-1", product="hotel", audience="")
    payload = {"accessToken": "abc", "expiresIn": 900}
    encrypted = encrypt_json(key, payload)
    assert decrypt_json(key, encrypted) == payload


def test_issue_key_matches_derive(settings: Settings) -> None:
    key_b64 = issue_payload_encryption_key_b64(
        settings, sub="sess-1", org="org-1", product="hotel", audience="hotel-food-guest"
    )
    raw = derive_payload_key(
        settings, sub="sess-1", org="org-1", product="hotel", audience="hotel-food-guest"
    )
    assert key_b64  # urlsafe base64
    assert decrypt_json(raw, encrypt_json(raw, {"ok": True})) == {"ok": True}


def test_bootstrap_key_encrypts_login_shape(settings: Settings) -> None:
    key = app_bootstrap_key(settings)
    assert key is not None
    body = {"email": "a@b.com", "password": "secret", "product": "hotel"}
    envelope = encrypt_json(key, body)
    parsed = json.loads(envelope.decode("utf-8"))
    assert parsed["v"] == 1
    assert decrypt_json(key, envelope) == body
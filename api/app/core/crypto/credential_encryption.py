"""Encrypt payment gateway credentials at rest (AES-256-GCM, v1)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_PREFIX = "pgcred.v1:"


def _derive_key(secret: str) -> bytes:
    raw = (secret or "").strip().encode("utf-8")
    if len(raw) < 16:
        raise ValueError("PAYMENT_CREDENTIALS_ENCRYPTION_KEY must be at least 16 characters")
    return hashlib.sha256(raw).digest()


def encrypt_credentials(secret: str, payload: dict[str, Any]) -> str:
    key = _derive_key(secret)
    nonce = os.urandom(12)
    plaintext = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    blob = nonce + ciphertext
    return _PREFIX + base64.urlsafe_b64encode(blob).decode("ascii")


def decrypt_credentials(secret: str, token: str) -> dict[str, Any]:
    if not token.startswith(_PREFIX):
        raise ValueError("Unknown credential blob version")
    raw = base64.urlsafe_b64decode(token[len(_PREFIX) :].encode("ascii"))
    nonce, ciphertext = raw[:12], raw[12:]
    key = _derive_key(secret)
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, None)
    data = json.loads(plaintext.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid credential payload")
    return data
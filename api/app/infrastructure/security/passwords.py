from __future__ import annotations

import hashlib
import hmac
from typing import Optional, Tuple

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerificationError

from app.core.config import Settings

_ARGON_PREFIX = "$argon2"
_ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, hash_len=32)


def _legacy_hash(password: str, settings: Settings) -> str:
    return hmac.new(
        settings.INVITATION_TOKEN_PEPPER.encode("utf-8"),
        password.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def hash_password(password: str, settings: Settings) -> str:
    """Argon2id hash; settings pepper is not mixed into Argon2 (self-contained PHC string)."""
    _ = settings
    return _ph.hash(password)


def verify_password(password: str, password_hash: str, settings: Settings) -> bool:
    if password_hash.startswith(_ARGON_PREFIX):
        try:
            return _ph.verify(password_hash, password)
        except (VerificationError, InvalidHash):
            return False
    expected = _legacy_hash(password, settings)
    return hmac.compare_digest(expected, password_hash)


def verify_password_with_upgrade(
    password: str,
    password_hash: str,
    settings: Settings,
) -> Tuple[bool, Optional[str]]:
    """Verify password; return a new Argon2 hash when legacy HMAC matched."""
    if password_hash.startswith(_ARGON_PREFIX):
        try:
            ok = _ph.verify(password_hash, password)
        except (VerificationError, InvalidHash):
            return False, None
        if ok and _ph.check_needs_rehash(password_hash):
            return True, hash_password(password, settings)
        return ok, None

    if not hmac.compare_digest(_legacy_hash(password, settings), password_hash):
        return False, None
    return True, hash_password(password, settings)
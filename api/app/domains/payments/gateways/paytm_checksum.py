"""Paytm official-style checksum (AES-128-CBC + SHA256)."""
from __future__ import annotations

import base64
import hashlib
import json
import random
import string
from typing import Any, Mapping

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_PAYTM_IV = b"@@@@&&&&####$$$$"


def _pkcs7_pad(data: bytes) -> bytes:
    pad_len = 16 - (len(data) % 16)
    return data + bytes([pad_len]) * pad_len


def _pkcs7_unpad(data: bytes) -> bytes:
    pad_len = data[-1]
    if pad_len < 1 or pad_len > 16:
        raise ValueError("invalid padding")
    return data[:-pad_len]


def _encrypt(input_str: str, merchant_key: str) -> str:
    key_bytes = merchant_key.encode("utf-8")
    if len(key_bytes) < 16:
        key_bytes = key_bytes.ljust(16, b"\0")
    else:
        key_bytes = key_bytes[:16]
    cipher = Cipher(algorithms.AES(key_bytes), modes.CBC(_PAYTM_IV), backend=default_backend())
    encryptor = cipher.encryptor()
    padded = _pkcs7_pad(input_str.encode("utf-8"))
    encrypted = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(encrypted).decode("ascii")


def _decrypt(checksum_hash: str, merchant_key: str) -> str:
    key_bytes = merchant_key.encode("utf-8")
    if len(key_bytes) < 16:
        key_bytes = key_bytes.ljust(16, b"\0")
    else:
        key_bytes = key_bytes[:16]
    cipher = Cipher(algorithms.AES(key_bytes), modes.CBC(_PAYTM_IV), backend=default_backend())
    decryptor = cipher.decryptor()
    raw = base64.b64decode(checksum_hash)
    decrypted = decryptor.update(raw) + decryptor.finalize()
    return _pkcs7_unpad(decrypted).decode("utf-8")


def _value_string(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), sort_keys=True)
    return str(value)


def _param_string(params: Mapping[str, Any]) -> str:
    flat = {k: v for k, v in params.items() if v is not None and str(v) != "" and k != "CHECKSUMHASH"}
    return "|".join(_value_string(flat[k]) for k in sorted(flat.keys()))


def _checksum_hash(paramstr: str, merchant_key: str, salt: str | None = None) -> str:
    salt_val = salt or "".join(random.choices(string.ascii_letters + string.digits, k=4))
    final_string = f"{paramstr}|{salt_val}"
    hash_string = hashlib.sha256(final_string.encode("utf-8")).hexdigest()
    return _encrypt(hash_string + salt_val, merchant_key)


def generate_checksum(params: Mapping[str, Any], merchant_key: str) -> str:
    return _checksum_hash(_param_string(params), merchant_key)


def verify_checksum(params: Mapping[str, Any], merchant_key: str, checksum_hash: str) -> bool:
    try:
        decrypted = _decrypt(checksum_hash, merchant_key)
        salt = decrypted[-4:]
        hash_expected = decrypted[:-4]
        paramstr = _param_string(params)
        final_string = f"{paramstr}|{salt}"
        calculated = hashlib.sha256(final_string.encode("utf-8")).hexdigest()
        return calculated == hash_expected
    except Exception:
        return False


def generate_body_signature(body: Mapping[str, Any], merchant_key: str) -> str:
    """Signature for JSON initiate/status API (body only)."""
    canonical = json.dumps(body, separators=(",", ":"), sort_keys=True)
    return _checksum_hash(canonical, merchant_key)
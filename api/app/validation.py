from __future__ import annotations

import re
from typing import Annotated

from pydantic import AfterValidator, EmailStr, Field, field_validator

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def _digits_only(value: str) -> str:
    return re.sub(r"\D", "", value)


def validate_phone(value: str) -> str:
    digits = _digits_only(value)
    if len(digits) < 10:
        raise ValueError("Phone number must have at least 10 digits")
    if len(digits) > 15:
        raise ValueError("Phone number is too long")
    return value.strip()


def validate_org_name(value: str) -> str:
    trimmed = value.strip()
    if len(trimmed) < 2:
        raise ValueError("Organization name is required (min 2 characters)")
    if len(trimmed) > 200:
        raise ValueError("Organization name is too long")
    return trimmed


PhoneStr = Annotated[str, AfterValidator(validate_phone)]
OrgNameStr = Annotated[str, AfterValidator(validate_org_name)]


def normalize_gst(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().upper()
    if len(normalized) != 15 or not GSTIN_RE.match(normalized):
        raise ValueError("Enter a valid 15-character GSTIN")
    return normalized


def normalize_pan(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().upper()
    if len(normalized) != 10 or not PAN_RE.match(normalized):
        raise ValueError("Enter a valid 10-character PAN")
    return normalized


class TaxBlockValidator:
    @staticmethod
    def apply(tax_registered: bool, gst: str | None, pan: str | None) -> tuple[bool, str | None, str | None]:
        if not tax_registered:
            return False, None, None
        if not gst or not pan:
            raise ValueError("GST and PAN are required when tax registered is true")
        return True, normalize_gst(gst), normalize_pan(pan)
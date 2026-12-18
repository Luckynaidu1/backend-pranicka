"""Persist bill WhatsApp number on reservation notes for later payment fulfillment."""
from __future__ import annotations

_BILL_WA_PREFIX = "[bill-whatsapp:"
_BILL_WA_SUFFIX = "]"


def embed_bill_whatsapp_in_notes(notes: str | None, phone: str) -> str:
    phone = (phone or "").strip()
    body = strip_bill_whatsapp_from_notes(notes or "")
    if not phone:
        return body
    tag = f"{_BILL_WA_PREFIX}{phone}{_BILL_WA_SUFFIX}"
    return f"{tag}\n{body}".strip() if body else tag


def bill_whatsapp_from_notes(notes: str | None) -> str:
    if not notes:
        return ""
    for line in notes.split("\n"):
        line = line.strip()
        if line.startswith(_BILL_WA_PREFIX) and line.endswith(_BILL_WA_SUFFIX):
            return line[len(_BILL_WA_PREFIX) : -len(_BILL_WA_SUFFIX)].strip()
    return ""


def strip_bill_whatsapp_from_notes(notes: str) -> str:
    lines = [
        ln
        for ln in notes.split("\n")
        if not (
            ln.strip().startswith(_BILL_WA_PREFIX) and ln.strip().endswith(_BILL_WA_SUFFIX)
        )
    ]
    return "\n".join(lines).strip()
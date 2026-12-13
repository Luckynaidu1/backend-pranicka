"""Serialize check-in party intake and companion ID document uploads."""
from __future__ import annotations

import json
from typing import Any, Mapping, MutableMapping, Optional

from app.domains.hotel.services.id_proof import (
    has_id_proof_upload_payload,
    persist_guest_id_proof_to_s3,
    validate_guest_id_proof_document,
)
from app.infrastructure.storage.s3 import is_s3_document_ref, resolve_document_url_for_client


def companion_proofs_to_json(rows: Optional[list[dict[str, Any]]]) -> Optional[str]:
    if not rows:
        return None
    return json.dumps(rows, ensure_ascii=False)


def companion_proofs_from_json(raw: Optional[str]) -> list[dict[str, Any]]:
    if not raw or not str(raw).strip():
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def companion_proofs_for_client(raw: Optional[str]) -> list[dict[str, Any]]:
    """Resolve companion ID document refs (e.g. s3://) for API / screen payloads."""
    rows: list[dict[str, Any]] = []
    for row in companion_proofs_from_json(raw):
        mapped = dict(row)
        url = mapped.get("idProofDocumentDataUrl")
        if url and isinstance(url, str):
            mapped["idProofDocumentDataUrl"] = resolve_document_url_for_client(url)
        rows.append(mapped)
    return rows


def intake_from_json(raw: Optional[str]) -> Optional[dict[str, Any]]:
    if not raw or not str(raw).strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def persist_companion_member_documents(
    members: list[Mapping[str, Any]],
    *,
    property_external_id: str,
    guest_external_id: str,
) -> list[dict[str, Any]]:
    stored: list[dict[str, Any]] = []
    for idx, member in enumerate(members):
        full_name = str(member.get("fullName") or "").strip()
        if not full_name:
            continue
        row: dict[str, Any] = {
            "fullName": full_name,
            "idProofType": str(member.get("idProofType") or "").strip(),
            "relation": str(member.get("relation") or "").strip(),
        }
        doc_payload: MutableMapping[str, Any] = {
            "idProofDocumentName": member.get("idProofDocumentName"),
            "idProofDocumentDataUrl": member.get("idProofDocumentDataUrl"),
            "idProofDocumentBase64": member.get("idProofDocumentBase64"),
            "idProofDocumentMimeType": member.get("idProofDocumentMimeType"),
        }
        if has_id_proof_upload_payload(doc_payload):
            validate_guest_id_proof_document(doc_payload, required=False)
            persist_guest_id_proof_to_s3(
                doc_payload,
                property_external_id=property_external_id,
                guest_external_id=f"{guest_external_id}-m{idx + 2}",
            )
            if doc_payload.get("idProofDocumentName"):
                row["idProofDocumentName"] = doc_payload.get("idProofDocumentName")
            if doc_payload.get("idProofDocumentDataUrl"):
                row["idProofDocumentDataUrl"] = doc_payload.get("idProofDocumentDataUrl")
            if doc_payload.get("idProofDocumentMimeType"):
                row["idProofDocumentMimeType"] = doc_payload.get("idProofDocumentMimeType")
        stored.append(row)
    return stored


def build_intake_snapshot(body: Mapping[str, Any], *, companions: list[dict[str, Any]]) -> dict[str, Any]:
    primary_doc: dict[str, Any] = {}
    for key in (
        "idProofDocumentName",
        "idProofDocumentDataUrl",
        "idProofDocumentMimeType",
    ):
        val = body.get(key)
        if val:
            primary_doc[key] = val
    primary_guest: dict[str, Any] = {
        "fullName": str(body.get("fullName") or "").strip(),
        "phone": str(body.get("phone") or "").strip(),
        "email": str(body.get("email") or "").strip(),
        "idProofType": str(body.get("idProofType") or "").strip(),
        "idProofNumber": str(body.get("idProofNumber") or "").strip(),
        "address": str(body.get("address") or "").strip(),
    }
    if primary_doc:
        primary_guest["idProofDocument"] = {
            "fileName": primary_doc.get("idProofDocumentName") or "id-document",
            "dataUrl": primary_doc.get("idProofDocumentDataUrl") or "",
            "mimeType": primary_doc.get("idProofDocumentMimeType") or "application/octet-stream",
        }
    members_out: list[dict[str, Any]] = []
    for m in companions:
        entry: dict[str, Any] = {
            "fullName": m.get("fullName") or "",
            "idProofType": m.get("idProofType") or "Aadhaar",
            "idProofNumber": "",
            "relation": m.get("relation") or "",
        }
        if m.get("idProofDocumentDataUrl") or m.get("idProofDocumentName"):
            entry["idProofDocument"] = {
                "fileName": m.get("idProofDocumentName") or "id-document",
                "dataUrl": m.get("idProofDocumentDataUrl") or "",
                "mimeType": m.get("idProofDocumentMimeType") or "application/octet-stream",
            }
        members_out.append(entry)
    guests_count = int(body.get("guestsCount") or 1)
    return {
        "primaryGuest": primary_guest,
        "purposeOfVisit": str(body.get("purposeOfVisit") or "").strip(),
        "memberCount": max(1, guests_count),
        "members": members_out,
    }


def companion_rows_from_body(body: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = body.get("members")
    if not isinstance(raw, list):
        return []
    return [m for m in raw if isinstance(m, dict)]


def encode_companion_proofs_from_body(
    body: Mapping[str, Any],
    *,
    property_external_id: str,
    guest_external_id: str,
) -> Optional[str]:
    members = companion_rows_from_body(body)
    if not members:
        return None
    stored = persist_companion_member_documents(
        members,
        property_external_id=property_external_id,
        guest_external_id=guest_external_id,
    )
    if not stored:
        return None
    return companion_proofs_to_json(stored)


def _companion_rows_json_ready(members: list[Mapping[str, Any]]) -> bool:
    """True when companion docs are already on S3 (or absent) — skip re-upload."""
    for member in members:
        b64 = member.get("idProofDocumentBase64")
        if isinstance(b64, str) and b64.strip():
            return False
        ref = member.get("idProofDocumentDataUrl")
        if isinstance(ref, str) and ref.strip():
            if ref.startswith("data:"):
                return False
            if not is_s3_document_ref(ref):
                return False
    return True


def _serialize_companion_rows(members: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for member in members:
        full_name = str(member.get("fullName") or "").strip()
        if not full_name:
            continue
        row: dict[str, Any] = {
            "fullName": full_name,
            "idProofType": str(member.get("idProofType") or "").strip(),
            "relation": str(member.get("relation") or "").strip(),
        }
        for key in ("idProofDocumentName", "idProofDocumentDataUrl", "idProofDocumentMimeType"):
            val = member.get(key)
            if val:
                row[key] = val
        rows.append(row)
    return rows


def merge_companion_lists(
    from_body: Optional[list[Mapping[str, Any]]],
    *,
    property_external_id: str,
    guest_external_id: str,
) -> Optional[str]:
    if not from_body:
        return None
    if _companion_rows_json_ready(from_body):
        rows = _serialize_companion_rows(from_body)
        return companion_proofs_to_json(rows) if rows else None
    stored = persist_companion_member_documents(
        from_body,
        property_external_id=property_external_id,
        guest_external_id=guest_external_id,
    )
    if not stored:
        return None
    return companion_proofs_to_json(stored)
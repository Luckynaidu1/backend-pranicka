"""Serialize check-in party intake and companion ID document uploads."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Mapping, Optional

from app.domains.hotel.services.errors import HotelValidationError
from app.domains.hotel.services.id_proof import (
    has_id_proof_upload_payload,
    id_proof_for_side,
    persist_guest_id_proof_to_s3,
    store_id_proof_binary_upload,
    stored_id_proof_for_side,
    validate_guest_id_proof_document,
    validate_guest_identity_documents,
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
        for key in ("idProofDocumentDataUrl", "idProofDocumentBackDataUrl"):
            url = mapped.get(key)
            if isinstance(url, str) and url:
                mapped[key] = resolve_document_url_for_client(url)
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
        for back in (False, True):
            doc_payload = id_proof_for_side(member, back=back)
            if not has_id_proof_upload_payload(doc_payload):
                continue
            validate_guest_id_proof_document(doc_payload, required=False)
            guest_ref = f"{guest_external_id}-m{idx + 2}"
            persist_guest_id_proof_to_s3(
                doc_payload,
                property_external_id=property_external_id,
                guest_external_id=f"{guest_ref}-back" if back else guest_ref,
            )
            row.update(stored_id_proof_for_side(doc_payload, back=back))
        stored.append(row)
    return stored


def _intake_document_fields(body: Mapping[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for back in (False, True):
        document = id_proof_for_side(body, back=back)
        if not document["idProofDocumentDataUrl"]:
            continue
        key = "idProofDocumentBack" if back else "idProofDocument"
        fields[key] = {
            "fileName": document["idProofDocumentName"] or "id-document",
            "dataUrl": document["idProofDocumentDataUrl"],
            "mimeType": document["idProofDocumentMimeType"] or "application/octet-stream",
        }
    return fields


def build_intake_snapshot(body: Mapping[str, Any], *, companions: list[dict[str, Any]]) -> dict[str, Any]:
    primary_guest: dict[str, Any] = {
        "fullName": str(body.get("fullName") or "").strip(),
        "phone": str(body.get("phone") or "").strip(),
        "email": str(body.get("email") or "").strip(),
        "idProofType": str(body.get("idProofType") or "").strip(),
        "idProofNumber": str(body.get("idProofNumber") or "").strip(),
        "address": str(body.get("address") or "").strip(),
    }
    primary_guest.update(_intake_document_fields(body))
    members_out: list[dict[str, Any]] = []
    for m in companions:
        entry: dict[str, Any] = {
            "fullName": m.get("fullName") or "",
            "idProofType": m.get("idProofType") or "Aadhaar",
            "idProofNumber": "",
            "relation": m.get("relation") or "",
        }
        entry.update(_intake_document_fields(m))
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
        for back in (False, True):
            doc = id_proof_for_side(member, back=back)
            b64 = doc["idProofDocumentBase64"]
            if isinstance(b64, str) and b64.strip():
                return False
            ref = doc["idProofDocumentDataUrl"]
            if isinstance(ref, str) and ref.strip() and not is_s3_document_ref(ref):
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
        for back in (False, True):
            row.update(stored_id_proof_for_side(id_proof_for_side(member, back=back), back=back))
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


def store_reception_id_documents(
    guest: dict[str, Any],
    companions: list[dict[str, Any]],
    uploads: list[Mapping[str, Any]],
    *,
    property_external_id: str,
    guest_external_id: str,
) -> None:
    """Validate the party's ID documents before writing distinct upload slots."""
    by_slot: dict[tuple[int, bool], Mapping[str, Any]] = {}
    for upload in uploads:
        role = upload.get("role")
        if role in ("primary", "primary_back"):
            guest_index = 0
        elif role in ("member", "member_back"):
            member_index = upload.get("memberIndex")
            if type(member_index) is not int or not 0 <= member_index < len(companions):
                raise HotelValidationError("Invalid companion ID document slot")
            guest_index = member_index + 1
        else:
            raise HotelValidationError("Invalid ID document slot")
        slot = (guest_index, role in ("primary_back", "member_back"))
        if slot in by_slot:
            raise HotelValidationError("An ID document side was uploaded more than once")
        if not isinstance(upload.get("payload"), bytes) or not upload["payload"]:
            raise HotelValidationError("Upload a non-empty ID document")
        by_slot[slot] = upload

    guests = [guest, *companions]
    for guest_index, row in enumerate(guests):
        validate_guest_identity_documents(
            row,
            f"guest {guest_index + 1}",
            uploaded_sides=tuple(back for back in (False, True) if (guest_index, back) in by_slot),
        )

    if not by_slot:
        return

    def upload_slot(slot: tuple[int, bool]) -> dict[str, str]:
        guest_index, back = slot
        upload = by_slot[slot]
        guest_ref = f"{guest_external_id}-m{guest_index + 1}" if guest_index else guest_external_id
        return store_id_proof_binary_upload(
            property_external_id=property_external_id,
            guest_external_id=f"{guest_ref}-back" if back else guest_ref,
            file_name=str(upload.get("fileName") or "id-document"),
            content_type=str(upload.get("contentType") or "application/octet-stream"),
            payload=upload["payload"],
            presign_view_url=False,
        )

    with ThreadPoolExecutor(max_workers=min(4, len(by_slot))) as pool:
        for (guest_index, back), stored in zip(by_slot, pool.map(upload_slot, by_slot)):
            row = guests[guest_index]
            row.update(stored_id_proof_for_side(stored, back=back))
            row.pop("idProofDocumentBackBase64" if back else "idProofDocumentBase64", None)

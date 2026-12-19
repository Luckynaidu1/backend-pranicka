"""Validate and persist Aadhaar / ID documents (data URLs, raw base64, or binary upload)."""
from __future__ import annotations

import base64
import binascii
import logging
from typing import Any, Mapping, MutableMapping, Optional

from app.core.config import get_settings
from app.domains.hotel.services.errors import HotelValidationError
from app.infrastructure.storage.s3 import (
    decode_data_url,
    is_s3_document_ref,
    s3_error_detail,
    upload_id_proof_object,
)

logger = logging.getLogger(__name__)

MAX_ID_DOCUMENT_BYTES = 5 * 1024 * 1024
ALLOWED_ID_MIMES = frozenset({"image/jpeg", "image/png", "image/webp", "application/pdf"})


def _base64_payload_size(b64: str) -> int:
    cleaned = "".join(b64.split())
    return (len(cleaned) * 3) // 4


def _data_url_payload_size(data_url: str) -> int:
    if "," in data_url:
        b64 = data_url.split(",", 1)[1]
        return _base64_payload_size(b64)
    return len(data_url.encode("utf-8"))


def _mime_from_data_url(data_url: str) -> Optional[str]:
    if not data_url.startswith("data:"):
        return None
    head = data_url.split(",", 1)[0]
    if ";" in head:
        return head.split(";", 1)[0][5:]
    return head[5:] or None


def _raw_base64_from_body(body: Mapping[str, Any]) -> Optional[str]:
    raw = body.get("idProofDocumentBase64")
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise HotelValidationError("Invalid ID document encoding")
    text = raw.strip()
    return text or None


def _document_reference_from_body(body: Mapping[str, Any]) -> Optional[str]:
    data_url = body.get("idProofDocumentDataUrl")
    if isinstance(data_url, str) and data_url.strip():
        return data_url.strip()
    return None


_ID_PROOF_FIELDS = ("Name", "DataUrl", "MimeType", "Base64")


def id_proof_for_side(body: Mapping[str, Any], *, back: bool) -> dict[str, Any]:
    prefix = "idProofDocumentBack" if back else "idProofDocument"
    return {f"idProofDocument{field}": body.get(f"{prefix}{field}") for field in _ID_PROOF_FIELDS}


def stored_id_proof_for_side(body: Mapping[str, Any], *, back: bool) -> dict[str, Any]:
    prefix = "idProofDocumentBack" if back else "idProofDocument"
    return {
        f"{prefix}{field}": value
        for field in ("Name", "DataUrl", "MimeType")
        if (value := body.get(f"idProofDocument{field}"))
    }


def has_id_proof_upload_payload(body: Mapping[str, Any]) -> bool:
    if _raw_base64_from_body(body):
        return True
    ref = _document_reference_from_body(body)
    if not ref:
        return False
    if is_s3_document_ref(ref):
        return True
    if ref.startswith("data:"):
        return True
    return False


def decode_id_proof_bytes(body: Mapping[str, Any]) -> tuple[bytes, str]:
    """Decode binary ID bytes from base64 field or data URL."""
    b64 = _raw_base64_from_body(body)
    mime_hint = (body.get("idProofDocumentMimeType") or "").split(";")[0].strip()

    if b64:
        try:
            payload = base64.b64decode(b64, validate=False)
        except (binascii.Error, ValueError) as exc:
            raise HotelValidationError("Invalid ID document base64; upload again") from exc
        if not mime_hint:
            mime_hint = "application/octet-stream"
        return payload, mime_hint

    data_url = _document_reference_from_body(body)
    if data_url and data_url.startswith("data:"):
        try:
            payload, mime = decode_data_url(data_url)
        except ValueError as exc:
            raise HotelValidationError("Could not read ID document; upload again") from exc
        return payload, mime_hint or mime

    raise HotelValidationError("ID document must be sent as a file, base64, or data URL")


def validate_guest_id_proof_document(body: Mapping[str, Any], *, required: bool = False) -> None:
    if required and not str(body.get("idProofNumber") or "").strip():
        raise HotelValidationError("ID number is required")

    ref = _document_reference_from_body(body)
    b64 = _raw_base64_from_body(body)

    if not ref and not b64:
        if required:
            raise HotelValidationError("ID document photo is required (Aadhaar or ID proof)")
        return

    if ref and is_s3_document_ref(ref):
        if not str(body.get("idProofDocumentName") or "").strip():
            raise HotelValidationError("ID document file name is required")
        return

    if b64:
        size = _base64_payload_size(b64)
        if size > MAX_ID_DOCUMENT_BYTES:
            raise HotelValidationError("ID document must be 5 MB or smaller")
        mime = (body.get("idProofDocumentMimeType") or "").split(";")[0].strip()
        if mime and mime not in ALLOWED_ID_MIMES:
            raise HotelValidationError("ID document must be JPG, PNG, WebP, or PDF")
        if not str(body.get("idProofDocumentName") or "").strip():
            raise HotelValidationError("ID document file name is required")
        return

    if not ref or not ref.startswith("data:"):
        raise HotelValidationError("Invalid ID document format; upload again from the hotel app")

    size = _data_url_payload_size(ref)
    if size > MAX_ID_DOCUMENT_BYTES:
        raise HotelValidationError("ID document must be 5 MB or smaller")

    mime = (body.get("idProofDocumentMimeType") or _mime_from_data_url(ref) or "").split(";")[0].strip()
    if mime and mime not in ALLOWED_ID_MIMES:
        raise HotelValidationError("ID document must be JPG, PNG, WebP, or PDF")

    if not str(body.get("idProofDocumentName") or "").strip():
        raise HotelValidationError("ID document file name is required")


def validate_guest_identity_documents(
    body: Mapping[str, Any],
    guest_label: str,
    *,
    uploaded_sides: tuple[bool, ...] = (),
    require_document: bool = False,
) -> None:
    aadhaar = str(body.get("idProofType") or "").strip().casefold() == "aadhaar"
    for back in (False, True) if aadhaar else (False,):
        if back in uploaded_sides:
            continue
        doc = id_proof_for_side(body, back=back)
        if aadhaar and not has_id_proof_upload_payload(doc):
            side = "back" if back else "front"
            raise HotelValidationError(f"Upload Aadhaar {side} for {guest_label}")
        validate_guest_id_proof_document(
            {**doc, "idProofNumber": body.get("idProofNumber")},
            required=require_document and not back,
        )


def _store_id_document_locally(body: MutableMapping[str, Any], payload: bytes, content_type: str) -> None:
    mime = content_type.split(";")[0].strip() or "application/octet-stream"
    b64 = base64.b64encode(payload).decode("ascii")
    body["idProofDocumentDataUrl"] = f"data:{mime};base64,{b64}"
    body.pop("idProofDocumentBase64", None)
    if not body.get("idProofDocumentMimeType"):
        body["idProofDocumentMimeType"] = mime


def persist_guest_id_proof_to_s3(
    body: MutableMapping[str, Any],
    *,
    property_external_id: str,
    guest_external_id: Optional[str] = None,
) -> None:
    """Upload ID bytes to S3 (pranika/dev/...) and replace payload with s3:// reference."""
    settings = get_settings()
    if (
        not settings.S3_ID_PROOF_ENABLED
        or not (settings.AWS_S3_BUCKET.strip() or settings.RAILWAY_S3_BUCKET.strip())
    ):
        b64 = _raw_base64_from_body(body)
        if b64 and not is_s3_document_ref(_document_reference_from_body(body) or ""):
            mime_hint = (body.get("idProofDocumentMimeType") or "application/octet-stream").split(";")[0].strip()
            body["idProofDocumentDataUrl"] = f"data:{mime_hint};base64,{b64}"
            body.pop("idProofDocumentBase64", None)
        return

    ref = _document_reference_from_body(body)
    if ref and is_s3_document_ref(ref):
        return

    if not has_id_proof_upload_payload(body):
        return

    file_name = str(body.get("idProofDocumentName") or "id-document")

    try:
        payload, mime = decode_id_proof_bytes(body)
    except HotelValidationError:
        raise
    except ValueError as exc:
        raise HotelValidationError("Could not read ID document; upload again") from exc

    if len(payload) > MAX_ID_DOCUMENT_BYTES:
        raise HotelValidationError("ID document must be 5 MB or smaller")

    mime_hint = (body.get("idProofDocumentMimeType") or "").split(";")[0].strip()
    content_type = mime_hint or mime
    if content_type not in ALLOWED_ID_MIMES:
        raise HotelValidationError("ID document must be JPG, PNG, WebP, or PDF")

    try:
        s3_uri = upload_id_proof_object(
            property_external_id=property_external_id,
            guest_external_id=guest_external_id or (str(body.get("id")) if body.get("id") else None),
            file_name=file_name,
            content_type=content_type,
            payload=payload,
        )
    except Exception as exc:
        detail = s3_error_detail(exc)
        if settings.S3_ID_PROOF_FALLBACK_ON_ERROR:
            logger.warning("S3 ID document upload failed (%s); storing in database instead.", detail)
            _store_id_document_locally(body, payload, content_type)
            return
        raise HotelValidationError(f"Could not store ID document in S3 — {detail}") from exc

    body["idProofDocumentDataUrl"] = s3_uri
    body.pop("idProofDocumentBase64", None)
    if not mime_hint:
        body["idProofDocumentMimeType"] = content_type


def store_id_proof_binary_upload(
    *,
    property_external_id: str,
    guest_external_id: Optional[str],
    file_name: str,
    content_type: str,
    payload: bytes,
    presign_view_url: bool = True,
) -> dict[str, str]:
    if len(payload) > MAX_ID_DOCUMENT_BYTES:
        raise HotelValidationError("ID document must be 5 MB or smaller")
    mime = (content_type or "").split(";")[0].strip() or "application/octet-stream"
    if mime not in ALLOWED_ID_MIMES:
        raise HotelValidationError("ID document must be JPG, PNG, WebP, or PDF")
    if not str(file_name or "").strip():
        raise HotelValidationError("ID document file name is required")

    settings = get_settings()
    if (
        not settings.S3_ID_PROOF_ENABLED
        or not (settings.AWS_S3_BUCKET.strip() or settings.RAILWAY_S3_BUCKET.strip())
    ):
        raise HotelValidationError("ID document storage is not configured")

    try:
        s3_uri = upload_id_proof_object(
            property_external_id=property_external_id,
            guest_external_id=guest_external_id,
            file_name=file_name,
            content_type=mime,
            payload=payload,
        )
    except Exception as exc:
        detail = s3_error_detail(exc)
        if settings.S3_ID_PROOF_FALLBACK_ON_ERROR:
            logger.warning("S3 ID document upload failed (%s); returning DB fallback reference.", detail)
            data_url = f"data:{mime};base64,{base64.b64encode(payload).decode('ascii')}"
            return {
                "idProofDocumentName": file_name,
                "idProofDocumentMimeType": mime,
                "idProofDocumentDataUrl": data_url,
                "idProofDocumentViewUrl": data_url,
                "storage": "database",
            }
        raise HotelValidationError(f"Could not store ID document in S3 — {detail}") from exc

    view_url = s3_uri
    if presign_view_url:
        from app.infrastructure.storage.s3 import presigned_get_url

        view_url = presigned_get_url(s3_uri)

    return {
        "idProofDocumentName": file_name,
        "idProofDocumentMimeType": mime,
        "idProofDocumentDataUrl": s3_uri,
        "idProofDocumentViewUrl": view_url,
        "storage": "s3",
    }


def store_id_proof_batch_binary_upload(
    *,
    property_external_id: str,
    items: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Upload multiple ID documents in one request. Each item: guestId?, fileName, contentType, payload (bytes)."""
    results: list[dict[str, str]] = []
    for item in items:
        payload = item.get("payload")
        if not isinstance(payload, (bytes, bytearray)) or len(payload) == 0:
            raise HotelValidationError("Each ID document file must be non-empty")
        guest_ext = str(item.get("guestId") or "").strip() or None
        file_name = str(item.get("fileName") or "id-document")
        content_type = str(item.get("contentType") or "application/octet-stream")
        results.append(
            store_id_proof_binary_upload(
                property_external_id=property_external_id,
                guest_external_id=guest_ext,
                file_name=file_name,
                content_type=content_type,
                payload=bytes(payload),
            )
        )
    return results
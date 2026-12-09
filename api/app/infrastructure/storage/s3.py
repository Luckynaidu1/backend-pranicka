"""S3 helpers for hotel guest ID documents (Aadhaar / ID photos)."""
from __future__ import annotations

import base64
import logging
import re
import uuid
from functools import lru_cache
from typing import Optional
from urllib.parse import quote

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_S3_URI_RE = re.compile(r"^s3://([^/]+)/(.+)$")


def normalize_s3_prefix(prefix: str) -> str:
    p = (prefix or "").strip()
    if p and not p.endswith("/"):
        p += "/"
    return p


def parse_s3_uri(uri: str) -> Optional[tuple[str, str]]:
    m = _S3_URI_RE.match(uri.strip())
    if not m:
        return None
    return m.group(1), m.group(2)


def is_s3_document_ref(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    return value.startswith("s3://")


def _safe_file_name(name: str) -> str:
    base = (name or "id-document").strip().replace("\\", "/").split("/")[-1]
    base = re.sub(r"[^\w.\-]+", "_", base)[:180]
    return base or "id-document"


def content_disposition_attachment(file_name: str) -> str:
    """HTTP header value safe for Starlette (latin-1) with UTF-8 filename fallback (RFC 5987)."""
    base = (file_name or "id-document").strip().replace("\\", "/").split("/")[-1][:180] or "id-document"
    ascii_name = _safe_file_name(base)
    encoded = quote(base, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def _key_segment(value: str, *, fallback: str = "unknown") -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", (value or "").strip())[:80]
    return cleaned or fallback


def s3_error_detail(exc: BaseException) -> str:
    if isinstance(exc, ModuleNotFoundError) and "boto3" in str(exc):
        return "boto3 is not installed — run: pip install -r requirements.txt (in platform-api/api)"
    name = exc.__class__.__name__
    try:
        from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError, NoRegionError

        if isinstance(exc, NoCredentialsError):
            return (
                "No AWS credentials found — set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY in api/.env, "
                "or configure ~/.aws/credentials and AWS_PROFILE"
            )
        if isinstance(exc, NoRegionError):
            return "AWS region is not configured (set AWS_REGION=ap-southeast-2)"
        if isinstance(exc, ClientError):
            err = exc.response.get("Error", {})
            code = err.get("Code", "ClientError")
            msg = err.get("Message", str(exc))
            return f"AWS S3 {code}: {msg}"
        if isinstance(exc, BotoCoreError):
            return f"AWS error: {exc}"
    except ImportError:
        pass
    return f"{name}: {exc}"


@lru_cache
def _boto3_client(bucket: str = ""):
    import boto3

    settings = get_settings()
    use_railway = bool(
        settings.RAILWAY_S3_ENDPOINT_URL.strip()
        and settings.RAILWAY_S3_BUCKET.strip()
        and bucket == settings.RAILWAY_S3_BUCKET
    )
    if use_railway:
        return boto3.client(
            "s3",
            region_name=settings.RAILWAY_S3_REGION.strip() or settings.AWS_REGION,
            endpoint_url=settings.RAILWAY_S3_ENDPOINT_URL.strip(),
            aws_access_key_id=settings.RAILWAY_S3_ACCESS_KEY_ID,
            aws_secret_access_key=settings.RAILWAY_S3_SECRET_ACCESS_KEY,
        )

    region = settings.AWS_REGION
    if settings.AWS_PROFILE.strip():
        session = boto3.Session(profile_name=settings.AWS_PROFILE.strip())
        return session.client("s3", region_name=region)
    kwargs: dict = {"region_name": region}
    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
    return boto3.client("s3", **kwargs)


def upload_id_proof_object(
    *,
    property_external_id: str,
    guest_external_id: Optional[str],
    file_name: str,
    content_type: str,
    payload: bytes,
) -> str:
    """Upload bytes; returns s3://bucket/key URI stored in the database."""
    settings = get_settings()
    railway_bucket = settings.RAILWAY_S3_BUCKET.strip()
    bucket = (
        railway_bucket
        if railway_bucket and settings.RAILWAY_S3_ENDPOINT_URL.strip()
        else settings.AWS_S3_BUCKET
    )
    prefix = normalize_s3_prefix(settings.AWS_S3_PREFIX)
    guest_part = guest_external_id or f"pending-{uuid.uuid4().hex[:12]}"
    safe = _safe_file_name(file_name)
    object_key = (
        f"{prefix}hotel/id-proofs/"
        f"{_key_segment(property_external_id)}/"
        f"{_key_segment(guest_part, fallback='pending')}/"
        f"{uuid.uuid4().hex}-{safe}"
    )
    client = _boto3_client(bucket)
    extra = {"ContentType": content_type or "application/octet-stream"}
    if settings.S3_ID_PROOF_SSE:
        extra["ServerSideEncryption"] = "AES256"
    client.put_object(Bucket=bucket, Key=object_key, Body=payload, **extra)
    logger.info("Stored ID document s3://%s/%s (%d bytes)", bucket, object_key, len(payload))
    return f"s3://{bucket}/{object_key}"


def get_s3_object_bytes(stored: str) -> bytes:
    """Load object bytes from an s3:// URI (server-side; avoids browser CORS on presigned URLs)."""
    parsed = parse_s3_uri(stored)
    if not parsed:
        raise ValueError("Invalid S3 URI")
    bucket, key = parsed
    client = _boto3_client(bucket)
    resp = client.get_object(Bucket=bucket, Key=key)
    body = resp.get("Body")
    if body is None:
        raise ValueError("Empty S3 object body")
    return body.read()


def presigned_get_url(stored: str, *, expires_seconds: Optional[int] = None) -> str:
    parsed = parse_s3_uri(stored)
    if not parsed:
        return stored
    bucket, key = parsed
    settings = get_settings()
    ttl = expires_seconds if expires_seconds is not None else settings.S3_ID_PROOF_PRESIGN_TTL_SECONDS
    client = _boto3_client(bucket)
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=max(60, ttl),
    )


def resolve_document_url_for_client(stored: Optional[str]) -> Optional[str]:
    if not stored:
        return None
    if is_s3_document_ref(stored):
        return presigned_get_url(stored)
    return stored


def decode_data_url(data_url: str) -> tuple[bytes, str]:
    if not data_url.startswith("data:"):
        raise ValueError("Not a data URL")
    header, _, payload = data_url.partition(",")
    if not payload:
        raise ValueError("Empty data URL payload")
    mime = "application/octet-stream"
    if ";" in header:
        mime = header.split(";", 1)[0][5:] or mime
    elif header.startswith("data:"):
        mime = header[5:] or mime
    if ";base64" not in header:
        raise ValueError("ID document must be base64-encoded data URL")
    raw = base64.b64decode(payload, validate=False)
    return raw, mime.split(";")[0].strip() or "application/octet-stream"
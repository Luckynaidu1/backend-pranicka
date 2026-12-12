"""S3 helpers for hotel guest ID documents (Aadhaar / ID photos)."""
from __future__ import annotations

import base64
import logging
import os
import re
import uuid
from functools import lru_cache
from typing import Optional
from urllib.parse import quote, urlparse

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


def _clear_blank_aws_profile_env() -> None:
    """Drop empty/whitespace AWS_PROFILE vars; botocore treats "" as a profile named '' and raises
    "The config profile () could not be found" even when explicit credentials are passed."""
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE"):
        value = os.environ.get(name)
        if value is not None and not value.strip():
            os.environ.pop(name, None)
            logger.info("Removed blank %s from environment before creating S3 client", name)


def railway_s3_configured(settings=None) -> bool:
    """Railway Object Storage is used whenever both bucket and endpoint are set."""
    settings = settings or get_settings()
    return bool(settings.RAILWAY_S3_BUCKET.strip() and settings.RAILWAY_S3_ENDPOINT_URL.strip())


def _resolve_bucket(settings) -> str:
    if railway_s3_configured(settings):
        return settings.RAILWAY_S3_BUCKET.strip()
    return settings.AWS_S3_BUCKET.strip()


@lru_cache
def _boto3_client(bucket: str = ""):
    import boto3

    settings = get_settings()
    _clear_blank_aws_profile_env()

    if railway_s3_configured(settings) and bucket.strip() == settings.RAILWAY_S3_BUCKET.strip():
        endpoint = settings.RAILWAY_S3_ENDPOINT_URL.strip()
        region = settings.RAILWAY_S3_REGION.strip() or settings.AWS_REGION
        if not (settings.RAILWAY_S3_ACCESS_KEY_ID.strip() and settings.RAILWAY_S3_SECRET_ACCESS_KEY.strip()):
            logger.warning("Railway S3 credentials are not set (RAILWAY_S3_ACCESS_KEY_ID/SECRET_ACCESS_KEY)")
        logger.info(
            "S3 client: backend=railway bucket=%s endpoint_host=%s region=%s",
            bucket,
            urlparse(endpoint).netloc or "?",
            region,
        )
        return boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint,
            aws_access_key_id=settings.RAILWAY_S3_ACCESS_KEY_ID.strip(),
            aws_secret_access_key=settings.RAILWAY_S3_SECRET_ACCESS_KEY.strip(),
        )

    region = settings.AWS_REGION
    profile = (settings.AWS_PROFILE or "").strip()
    logger.info("S3 client: backend=aws bucket=%s region=%s profile_set=%s", bucket, region, bool(profile))
    if profile:
        session = boto3.Session(profile_name=profile)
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
    bucket = _resolve_bucket(settings)
    prefix = normalize_s3_prefix(settings.AWS_S3_PREFIX)
    guest_part = guest_external_id or f"pending-{uuid.uuid4().hex[:12]}"
    safe = _safe_file_name(file_name)
    object_key = (
        f"{prefix}hotel/id-proofs/"
        f"{_key_segment(property_external_id)}/"
        f"{_key_segment(guest_part, fallback='pending')}/"
        f"{uuid.uuid4().hex}-{safe}"
    )
    try:
        client = _boto3_client(bucket)
    except Exception as exc:
        logger.error("Could not create S3 client for bucket=%s: %s", bucket, s3_error_detail(exc))
        raise
    extra = {"ContentType": content_type or "application/octet-stream"}
    if settings.S3_ID_PROOF_SSE:
        extra["ServerSideEncryption"] = "AES256"
    try:
        client.put_object(Bucket=bucket, Key=object_key, Body=payload, **extra)
    except Exception as exc:
        logger.error(
            "S3 put_object failed bucket=%s key=%s (%s): %s",
            bucket,
            object_key,
            exc.__class__.__name__,
            s3_error_detail(exc),
        )
        raise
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
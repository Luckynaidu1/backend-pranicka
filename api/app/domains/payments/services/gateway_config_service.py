"""CRUD for per-tenant gateway configs."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto.credential_encryption import encrypt_credentials
from app.db.models.payments import PaymentGatewayConfig
from app.domains.payments.gateways.factory import build_gateway
from app.domains.payments.schemas.gateway_schemas import (
    GatewayCredentialsIn,
    PaymentGatewayConnectIn,
    PaymentGatewayPublicOut,
    PaymentGatewayUpdateIn,
)


def mask_merchant_id(value: str) -> str:
    v = (value or "").strip()
    if len(v) <= 8:
        return "****"
    return f"{v[:4]}…{v[-2:]}"


def _secrets_dict(creds: GatewayCredentialsIn) -> dict[str, str]:
    data = creds.model_dump(exclude_none=True)
    return {k: str(v) for k, v in data.items() if v}


def to_public(row: PaymentGatewayConfig, property_external: str | None = None) -> PaymentGatewayPublicOut:
    return PaymentGatewayPublicOut(
        id=row.id,
        gateway_name=row.gateway_name,
        merchant_id_masked=mask_merchant_id(row.merchant_id),
        environment=row.environment,
        is_active=row.is_active,
        is_default=row.is_default,
        connection_status=row.connection_status,
        property_id=property_external,
        last_connected_at=row.last_connected_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_gateways(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_uuid: uuid.UUID | None,
) -> list[PaymentGatewayConfig]:
    stmt = select(PaymentGatewayConfig).where(PaymentGatewayConfig.organization_id == organization_id)
    if property_uuid is not None:
        stmt = stmt.where(
            (PaymentGatewayConfig.property_id == property_uuid) | (PaymentGatewayConfig.property_id.is_(None))
        )
    return list(db.scalars(stmt.order_by(PaymentGatewayConfig.gateway_name)).all())


def get_gateway_for_org(
    db: Session, gateway_id: uuid.UUID, organization_id: uuid.UUID
) -> PaymentGatewayConfig:
    row = db.get(PaymentGatewayConfig, gateway_id)
    if not row or row.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return row


def _clear_other_defaults(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_id: uuid.UUID | None,
    except_id: uuid.UUID | None = None,
) -> None:
    stmt = select(PaymentGatewayConfig).where(
        PaymentGatewayConfig.organization_id == organization_id,
        PaymentGatewayConfig.is_default.is_(True),
    )
    if property_id is None:
        stmt = stmt.where(PaymentGatewayConfig.property_id.is_(None))
    else:
        stmt = stmt.where(PaymentGatewayConfig.property_id == property_id)
    for other in db.scalars(stmt).all():
        if except_id and other.id == except_id:
            continue
        other.is_default = False


def connect_gateway(
    db: Session,
    settings: Settings,
    *,
    organization_id: uuid.UUID,
    property_uuid: uuid.UUID | None,
    body: PaymentGatewayConnectIn,
) -> PaymentGatewayConfig:
    secrets = _secrets_dict(body.credentials)
    if not secrets:
        raise HTTPException(status_code=400, detail="Gateway credentials are required")

    scope_filters = [
        PaymentGatewayConfig.organization_id == organization_id,
        PaymentGatewayConfig.gateway_name == body.gateway_name,
    ]
    if property_uuid is None:
        scope_filters.append(PaymentGatewayConfig.property_id.is_(None))
    else:
        scope_filters.append(PaymentGatewayConfig.property_id == property_uuid)
    existing = db.scalar(select(PaymentGatewayConfig).where(*scope_filters))
    if existing:
        raise HTTPException(status_code=409, detail="Gateway already configured for this scope")

    enc = encrypt_credentials(settings.PAYMENT_CREDENTIALS_ENCRYPTION_KEY, secrets)
    row = PaymentGatewayConfig(
        organization_id=organization_id,
        property_id=property_uuid,
        gateway_name=body.gateway_name,
        merchant_id=body.merchant_id.strip(),
        encrypted_credentials=enc,
        environment=body.environment,
        is_active=body.is_active,
        is_default=body.is_default,
        connection_status="disconnected",
    )
    if body.is_default:
        _clear_other_defaults(db, organization_id=organization_id, property_id=property_uuid)
    db.add(row)
    db.flush()
    adapter = build_gateway(settings, row)
    ok, msg = adapter.test_connection()
    row.connection_status = "connected" if ok else "error"
    if ok:
        row.last_connected_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def update_gateway(
    db: Session,
    settings: Settings,
    row: PaymentGatewayConfig,
    body: PaymentGatewayUpdateIn,
) -> PaymentGatewayConfig:
    if body.merchant_id is not None:
        row.merchant_id = body.merchant_id.strip()
    if body.environment is not None:
        row.environment = body.environment
    if body.is_active is not None:
        row.is_active = body.is_active
    if body.credentials is not None:
        secrets = _secrets_dict(body.credentials)
        if secrets:
            row.encrypted_credentials = encrypt_credentials(settings.PAYMENT_CREDENTIALS_ENCRYPTION_KEY, secrets)
            adapter = build_gateway(settings, row)
            ok, msg = adapter.test_connection()
            row.connection_status = "connected" if ok else "error"
            if ok:
                row.last_connected_at = datetime.now(timezone.utc)
            elif msg:
                logger.warning("Gateway update test_connection failed: %s", msg)
    db.commit()
    db.refresh(row)
    return row


def set_active(db: Session, row: PaymentGatewayConfig, active: bool) -> PaymentGatewayConfig:
    row.is_active = active
    db.commit()
    db.refresh(row)
    return row


def set_default(db: Session, row: PaymentGatewayConfig) -> PaymentGatewayConfig:
    _clear_other_defaults(
        db, organization_id=row.organization_id, property_id=row.property_id, except_id=row.id
    )
    row.is_default = True
    db.commit()
    db.refresh(row)
    return row


def disconnect_gateway(db: Session, row: PaymentGatewayConfig) -> None:
    db.delete(row)
    db.commit()


def test_gateway(settings: Settings, row: PaymentGatewayConfig) -> tuple[bool, str]:
    adapter = build_gateway(settings, row)
    return adapter.test_connection()


def resolve_active_gateway(
    db: Session,
    *,
    organization_id: uuid.UUID,
    property_uuid: uuid.UUID | None,
    gateway_name: str | None,
) -> PaymentGatewayConfig:
    stmt = select(PaymentGatewayConfig).where(
        PaymentGatewayConfig.organization_id == organization_id,
        PaymentGatewayConfig.is_active.is_(True),
    )
    if property_uuid is not None:
        stmt = stmt.where(
            (PaymentGatewayConfig.property_id == property_uuid) | (PaymentGatewayConfig.property_id.is_(None))
        )
    if gateway_name:
        stmt = stmt.where(PaymentGatewayConfig.gateway_name == gateway_name)
    rows = list(db.scalars(stmt).all())
    if not rows:
        raise HTTPException(status_code=404, detail="No active payment gateway configured")
    if gateway_name:
        return rows[0]
    default = next((r for r in rows if r.is_default), None)
    return default or rows[0]
"""Resolve tenant gateway config for property-scoped checkout."""
from __future__ import annotations

import uuid
from typing import List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.hotel import HotelProperty
from app.db.models.payments import PaymentGatewayConfig, PaymentTransaction
from app.domains.payments.gateways.base import PaymentGatewayAdapter
from app.domains.payments.gateways.factory import build_gateway, build_razorpay_fallback
from app.domains.payments.schemas.gateway_schemas import PaymentGatewayPublicOut
from app.domains.payments.services import gateway_config_service as gw_svc
from app.domains.payments.services.gateway_config_service import resolve_active_gateway


def _property_gateway_config_count(
    db: Session, *, organization_id: uuid.UUID, property_uuid: Optional[uuid.UUID]
) -> int:
    stmt = select(func.count(PaymentGatewayConfig.id)).where(
        PaymentGatewayConfig.organization_id == organization_id
    )
    if property_uuid is not None:
        stmt = stmt.where(
            (PaymentGatewayConfig.property_id == property_uuid)
            | (PaymentGatewayConfig.property_id.is_(None))
        )
    return int(db.scalar(stmt) or 0)


def checkout_gateways_for_property(
    db: Session,
    settings: Settings,
    *,
    organization_id: uuid.UUID,
    property_row: HotelProperty,
) -> List[PaymentGatewayPublicOut]:
    active = [
        r
        for r in gw_svc.list_gateways(db, organization_id=organization_id, property_uuid=property_row.id)
        if r.is_active
    ]
    if active:
        return [gw_svc.to_public(r, property_row.external_id) for r in active]
    configured = _property_gateway_config_count(
        db, organization_id=organization_id, property_uuid=property_row.id
    )
    if configured > 0:
        raise HTTPException(
            status_code=422,
            detail="This property has payment gateways configured but none are active. Activate a gateway in hotel settings.",
        )
    return []


def resolve_gateway_for_checkout(
    db: Session,
    settings: Settings,
    *,
    organization_id: uuid.UUID,
    property_uuid: Optional[uuid.UUID],
    gateway_name: Optional[str],
) -> Tuple[Optional[PaymentGatewayConfig], PaymentGatewayAdapter, str]:
    """Returns (config row or None for env fallback, adapter, gateway_name)."""
    configured = _property_gateway_config_count(
        db, organization_id=organization_id, property_uuid=property_uuid
    )
    try:
        cfg = resolve_active_gateway(
            db,
            organization_id=organization_id,
            property_uuid=property_uuid,
            gateway_name=gateway_name,
        )
        return cfg, build_gateway(settings, cfg), cfg.gateway_name
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        if configured > 0:
            raise HTTPException(
                status_code=422,
                detail="Property payment gateway is not active. Activate it before accepting payments.",
            ) from exc
        if gateway_name:
            raise HTTPException(
                status_code=404,
                detail="No active payment gateway configured for the requested provider.",
            ) from exc
        raise HTTPException(
            status_code=404,
            detail="Configure an active property payment gateway before checkout.",
        ) from exc


def adapter_for_transaction(
    db: Session, settings: Settings, txn: PaymentTransaction
) -> PaymentGatewayAdapter:
    if txn.gateway_config_id:
        cfg = db.get(PaymentGatewayConfig, txn.gateway_config_id)
        if not cfg:
            raise HTTPException(status_code=500, detail="Gateway configuration missing")
        return build_gateway(settings, cfg)
    if txn.gateway_name == "razorpay":
        fb = build_razorpay_fallback(settings)
        if fb:
            return fb
    raise HTTPException(status_code=500, detail="Payment gateway unavailable for this transaction")
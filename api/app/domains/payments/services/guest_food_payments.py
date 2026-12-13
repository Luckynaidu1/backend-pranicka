"""Food-guest checkout via tenant payment gateways."""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.payments import PaymentTransaction
from app.domains.hotel.services import food_db
from app.domains.hotel.services.food_qr_sessions import FoodGuestContext
from app.domains.payments.schemas.gateway_schemas import (
    FoodCartLineIn,
    PaymentGatewayPublicOut,
    PaymentInitiateIn,
    PaymentInitiateOut,
    PaymentVerifyIn,
)
from app.domains.payments.services import payment_service as pay_svc
from app.domains.payments.services.gateway_resolve import checkout_gateways_for_property


def _checkout_response(out: PaymentInitiateOut) -> dict[str, Any]:
    checkout = out.checkout or {}
    base: dict[str, Any] = {
        "transaction_id": str(out.transaction_id),
        "internal_transaction_id": out.internal_transaction_id,
        "gateway_name": out.gateway_name,
        "payment_status": out.payment_status,
        "checkout": checkout,
    }
    if checkout.get("provider") == "razorpay":
        base.update(
            {
                "order_id": checkout.get("order_id"),
                "amount": checkout.get("amount"),
                "currency": checkout.get("currency"),
                "key_id": checkout.get("key_id"),
            }
        )
    return base


def _txn_for_food_session(
    db: Session, food: FoodGuestContext, transaction_id: uuid.UUID
) -> PaymentTransaction:
    org_id = uuid.UUID(food.organization_id)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, org_id)
    if txn.order_id != food.session_id or txn.order_type != "food_checkout":
        raise HTTPException(status_code=403, detail="Transaction does not belong to this session")
    return txn


def list_food_guest_active_gateways(
    db: Session, settings: Settings, food: FoodGuestContext
) -> list[PaymentGatewayPublicOut]:
    org_id = uuid.UUID(food.organization_id)
    prop = food_db.resolve_property_row(db, org_id, food.property_external_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    return checkout_gateways_for_property(db, settings, organization_id=org_id, property_row=prop)


def initiate_food_guest_checkout(
    db: Session,
    settings: Settings,
    food: FoodGuestContext,
    *,
    items: list[dict[str, Any]],
    gateway_name: Optional[str] = None,
    payment_method: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    redirect_url: Optional[str] = None,
) -> dict[str, Any]:
    org_id = uuid.UUID(food.organization_id)
    prop = food_db.resolve_property_row(db, org_id, food.property_external_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    cart = [FoodCartLineIn(**line) for line in items]
    notes: dict[str, str] | None = None
    if redirect_url:
        notes = {"redirect_url": redirect_url.strip()}
    body = PaymentInitiateIn(
        order_id=food.session_id,
        order_type="food_checkout",
        property_id=prop.external_id,
        gateway_name=gateway_name,
        food_cart_items=cart,
        payment_method=payment_method,
        idempotency_key=idempotency_key,
        notes=notes,
    )
    out = pay_svc.initiate_payment(db, settings, organization_id=org_id, property_row=prop, body=body)
    return _checkout_response(out)


def food_guest_payment_status(
    db: Session, food: FoodGuestContext, transaction_id: uuid.UUID
) -> dict[str, Any]:
    txn = _txn_for_food_session(db, food, transaction_id)
    return pay_svc.transaction_to_status(txn).model_dump()


def confirm_food_guest_checkout(
    db: Session, settings: Settings, food: FoodGuestContext, *, transaction_id: uuid.UUID
) -> dict[str, Any]:
    """Poll provider status using stored gateway order id (Paytm / PhonePe / post-redirect)."""
    txn = _txn_for_food_session(db, food, transaction_id)
    order_id = (txn.gateway_order_id or "").strip()
    if not order_id:
        raise HTTPException(status_code=400, detail="Payment order id missing")
    status = pay_svc.verify_payment(
        db,
        settings,
        txn,
        PaymentVerifyIn(
            gateway_order_id=order_id,
            gateway_payment_id=txn.gateway_transaction_id or "",
            gateway_signature="",
        ),
    )
    return {"verified": status.payment_status == "SUCCESS", "payment_status": status.payment_status}


def verify_food_guest_checkout(
    db: Session,
    settings: Settings,
    food: FoodGuestContext,
    *,
    transaction_id: uuid.UUID,
    gateway_order_id: str,
    gateway_payment_id: str,
    gateway_signature: str = "",
) -> dict[str, Any]:
    txn = _txn_for_food_session(db, food, transaction_id)
    status = pay_svc.verify_payment(
        db,
        settings,
        txn,
        PaymentVerifyIn(
            gateway_order_id=gateway_order_id,
            gateway_payment_id=gateway_payment_id,
            gateway_signature=gateway_signature,
        ),
    )
    return {
        "verified": status.payment_status == "SUCCESS",
        "payment_status": status.payment_status,
        "razorpay_order_id": gateway_order_id,
        "razorpay_payment_id": gateway_payment_id,
    }
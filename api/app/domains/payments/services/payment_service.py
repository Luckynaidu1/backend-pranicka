"""Initiate and verify tenant-scoped payments."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.hotel import HotelProperty
from app.db.models.payments import PaymentTransaction
from app.domains.hotel.services import food_db
from app.domains.payments.schemas.gateway_schemas import (
    PaymentInitiateIn,
    PaymentInitiateOut,
    PaymentStatusOut,
    PaymentTransactionDetailOut,
    PaymentVerifyIn,
)
from app.domains.payments.services.gateway_resolve import adapter_for_transaction, resolve_gateway_for_checkout
from app.domains.payments.services.payment_fulfillment import fulfill_payment_if_needed
from app.domains.payments.services.payment_order_amount import resolve_payable


def _internal_txn_id() -> str:
    return f"txn_{uuid.uuid4().hex}"


def _checkout_payload(txn: PaymentTransaction) -> dict:
    ref = txn.gateway_response_reference
    if isinstance(ref, dict):
        if ref.get("provider"):
            return ref
        nested = ref.get("checkout")
        if isinstance(nested, dict):
            return nested
    return {}


def initiate_payment(
    db: Session,
    settings: Settings,
    *,
    organization_id: uuid.UUID,
    property_row: Optional[HotelProperty],
    body: PaymentInitiateIn,
) -> PaymentInitiateOut:
    if body.idempotency_key:
        existing = db.scalar(
            select(PaymentTransaction).where(PaymentTransaction.idempotency_key == body.idempotency_key)
        )
        if existing:
            return PaymentInitiateOut(
                transaction_id=existing.id,
                internal_transaction_id=existing.internal_transaction_id,
                gateway_name=existing.gateway_name,
                payment_status=existing.payment_status,
                checkout=_checkout_payload(existing),
            )

    property_uuid = property_row.id if property_row else None
    cart_items = (
        [line.model_dump() for line in body.food_cart_items] if body.food_cart_items else None
    )
    guests_count: Optional[int] = body.guests_count
    check_in: Optional[str] = body.check_in
    check_out: Optional[str] = body.check_out
    if body.notes:
        if body.notes.get("guests_count"):
            try:
                guests_count = int(body.notes["guests_count"])
            except ValueError:
                pass
        check_in = check_in or body.notes.get("check_in")
        check_out = check_out or body.notes.get("check_out")
    resolved = resolve_payable(
        db,
        organization_id=organization_id,
        property_row=property_row,
        order_type=body.order_type,
        order_id=body.order_id,
        food_cart_items=cart_items,
        guests_count=guests_count,
        check_in=check_in,
        check_out=check_out,
    )
    amount = resolved.amount_paise
    property_uuid = property_uuid or resolved.property_id

    cfg, adapter, gateway_name = resolve_gateway_for_checkout(
        db,
        settings,
        organization_id=organization_id,
        property_uuid=property_uuid,
        gateway_name=body.gateway_name,
    )
    pending_txn_id = uuid.uuid4()
    internal_id = _internal_txn_id()
    receipt = body.order_id[:40]
    payment_notes = dict(body.notes) if body.notes else None
    if payment_notes and payment_notes.get("redirect_url") and "__TRANSACTION_ID__" in payment_notes["redirect_url"]:
        payment_notes["redirect_url"] = payment_notes["redirect_url"].replace(
            "__TRANSACTION_ID__", str(pending_txn_id)
        )
    result = adapter.create_payment(
        amount_paise=amount,
        currency=resolved.currency,
        internal_txn_id=internal_id,
        receipt=receipt,
        notes=payment_notes,
    )
    checkout = dict(result.checkout)
    if body.order_type == "food_checkout" and resolved.food_cart:
        food_db.save_guest_checkout_cart(
            db,
            session_id=body.order_id,
            organization_id=organization_id,
            property_id=property_uuid,
            cart_items=resolved.food_cart,
            total_paise=amount,
            razorpay_order_id=str(result.gateway_order_id),
        )
        checkout["food_checkout"] = {"razorpay_order_id": result.gateway_order_id}

    txn = PaymentTransaction(
        id=pending_txn_id,
        organization_id=organization_id,
        property_id=property_uuid,
        order_type=body.order_type,
        order_id=body.order_id,
        gateway_config_id=cfg.id if cfg else None,
        gateway_name=gateway_name,
        internal_transaction_id=internal_id,
        gateway_order_id=result.gateway_order_id,
        amount=amount,
        currency=resolved.currency,
        payment_method=body.payment_method,
        payment_status="INITIATED",
        gateway_response_reference=checkout,
        idempotency_key=body.idempotency_key,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return PaymentInitiateOut(
        transaction_id=txn.id,
        internal_transaction_id=txn.internal_transaction_id,
        gateway_name=txn.gateway_name,
        payment_status=txn.payment_status,
        checkout=checkout,
    )


def apply_verification(
    db: Session,
    settings: Settings,
    txn: PaymentTransaction,
    verified_success: bool,
    *,
    gateway_transaction_id: str,
    gateway_order_id: str,
    failure_reason: str | None,
    raw: dict,
) -> PaymentTransaction:
    if txn.payment_status == "SUCCESS":
        fulfill_payment_if_needed(db, txn)
        return txn
    if verified_success:
        txn.payment_status = "SUCCESS"
        txn.gateway_transaction_id = gateway_transaction_id or txn.gateway_transaction_id
        txn.gateway_order_id = gateway_order_id or txn.gateway_order_id
        txn.paid_at = datetime.now(timezone.utc)
        txn.failure_reason = None
    else:
        txn.payment_status = "FAILED"
        txn.failure_reason = failure_reason
    ref = dict(txn.gateway_response_reference or {})
    ref["verify"] = raw
    txn.gateway_response_reference = ref
    db.commit()
    db.refresh(txn)
    if verified_success:
        fulfill_payment_if_needed(db, txn)
    return txn


def verify_payment(
    db: Session,
    settings: Settings,
    txn: PaymentTransaction,
    body: PaymentVerifyIn,
) -> PaymentStatusOut:
    if txn.payment_status == "SUCCESS":
        fulfill_payment_if_needed(db, txn)
        return transaction_to_status(txn)
    adapter = adapter_for_transaction(db, settings, txn)
    result = adapter.verify_payment(
        gateway_order_id=body.gateway_order_id,
        gateway_payment_id=body.gateway_payment_id,
        gateway_signature=body.gateway_signature,
    )
    if result.success and result.amount and result.amount != txn.amount:
        raise HTTPException(status_code=400, detail="Paid amount does not match order")
    txn = apply_verification(
        db,
        settings,
        txn,
        result.success,
        gateway_transaction_id=result.gateway_transaction_id,
        gateway_order_id=result.gateway_order_id,
        failure_reason=result.failure_reason,
        raw=result.raw,
    )
    return transaction_to_status(txn)


def transaction_to_status(txn: PaymentTransaction) -> PaymentStatusOut:
    return PaymentStatusOut(
        transaction_id=txn.id,
        order_id=txn.order_id,
        order_type=txn.order_type,
        gateway_name=txn.gateway_name,
        payment_status=txn.payment_status,
        amount=txn.amount,
        amount_refunded_paise=int(txn.amount_refunded_paise or 0),
        currency=txn.currency,
        gateway_transaction_id=txn.gateway_transaction_id,
        gateway_order_id=txn.gateway_order_id,
        failure_reason=txn.failure_reason,
        paid_at=txn.paid_at,
        internal_transaction_id=txn.internal_transaction_id,
        payment_method=txn.payment_method,
        created_at=txn.created_at,
        fulfilled_at=txn.fulfilled_at,
    )


def transaction_to_detail(txn: PaymentTransaction) -> PaymentTransactionDetailOut:
    base = transaction_to_status(txn)
    ref = txn.gateway_response_reference if isinstance(txn.gateway_response_reference, dict) else {}
    safe_ref = {
        k: v
        for k, v in ref.items()
        if k not in ("key_secret", "merchant_key", "salt_key", "webhook_secret")
    }
    return PaymentTransactionDetailOut(
        **base.model_dump(),
        gateway_response_safe=safe_ref,
    )


def get_transaction_for_org(db: Session, txn_id: uuid.UUID, organization_id: uuid.UUID) -> PaymentTransaction:
    txn = db.get(PaymentTransaction, txn_id)
    if not txn or txn.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return txn


def list_transactions(
    db: Session,
    *,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    status: str | None,
    gateway_name: str | None,
    order_id: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> tuple[list[PaymentTransaction], int]:
    filters = [PaymentTransaction.organization_id == organization_id]
    if status:
        filters.append(PaymentTransaction.payment_status == status)
    if gateway_name:
        filters.append(PaymentTransaction.gateway_name == gateway_name)
    if order_id:
        q = order_id.strip()
        filters.append(
            or_(
                PaymentTransaction.order_id.ilike(f"%{q}%"),
                PaymentTransaction.internal_transaction_id.ilike(f"%{q}%"),
                PaymentTransaction.gateway_transaction_id.ilike(f"%{q}%"),
            )
        )
    if date_from:
        filters.append(PaymentTransaction.created_at >= date_from)
    if date_to:
        filters.append(PaymentTransaction.created_at <= date_to)

    stmt = select(PaymentTransaction).where(*filters)
    count_stmt = select(func.count(PaymentTransaction.id)).where(*filters)
    total = db.scalar(count_stmt) or 0
    rows = list(
        db.scalars(
            stmt.order_by(PaymentTransaction.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        ).all()
    )
    return rows, int(total)
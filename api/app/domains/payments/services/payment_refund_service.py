"""Refund initiation and status for payment transactions."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.payments import PaymentRefund, PaymentTransaction
from app.domains.payments.services.gateway_resolve import adapter_for_transaction


def _inflight_refund_paise(db: Session, txn_id: uuid.UUID) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(PaymentRefund.amount_paise), 0)).where(
            PaymentRefund.payment_transaction_id == txn_id,
            PaymentRefund.status.in_(("PENDING", "INITIATED")),
        )
    )
    return int(total or 0)


def initiate_refund(
    db: Session,
    settings: Settings,
    *,
    organization_id: uuid.UUID,
    txn: PaymentTransaction,
    amount_paise: int,
    idempotency_key: str | None,
    created_by: str | None,
) -> PaymentRefund:
    if txn.payment_status not in ("SUCCESS", "PARTIALLY_REFUNDED"):
        raise HTTPException(status_code=400, detail="Only successful payments can be refunded")
    if not txn.gateway_transaction_id:
        raise HTTPException(status_code=400, detail="Payment has no gateway transaction id")
    if amount_paise < 100:
        raise HTTPException(status_code=400, detail="Refund amount must be at least 100 paise")

    if idempotency_key:
        existing = db.scalar(select(PaymentRefund).where(PaymentRefund.idempotency_key == idempotency_key))
        if existing:
            return existing

    settled = int(txn.amount_refunded_paise or 0)
    inflight = _inflight_refund_paise(db, txn.id)
    refundable = txn.amount - settled - inflight
    if amount_paise > refundable:
        raise HTTPException(status_code=400, detail=f"Refund exceeds refundable balance ({refundable} paise)")

    adapter = adapter_for_transaction(db, settings, txn)
    if not hasattr(adapter, "refund_payment"):
        raise HTTPException(status_code=400, detail=f"{txn.gateway_name} does not support refunds via API")

    row = PaymentRefund(
        payment_transaction_id=txn.id,
        organization_id=organization_id,
        amount_paise=amount_paise,
        currency=txn.currency,
        status="INITIATED",
        idempotency_key=idempotency_key,
        created_by=created_by,
    )
    db.add(row)
    db.flush()

    provider_payment_id = (txn.gateway_transaction_id or "").strip()
    if txn.gateway_name == "paytm":
        provider_payment_id = (txn.gateway_order_id or provider_payment_id).strip()
    try:
        result = adapter.refund_payment(gateway_payment_id=provider_payment_id, amount_paise=amount_paise)
    except NotImplementedError as exc:
        row.status = "FAILED"
        row.failure_reason = str(exc)
        db.commit()
        raise HTTPException(status_code=501, detail=str(exc)) from exc

    success = bool(result.get("success"))
    row.gateway_refund_id = str(result.get("gateway_refund_id") or "")
    row.gateway_response = result
    row.status = "SUCCESS" if success else "PENDING"
    if not success and result.get("failure_reason"):
        row.failure_reason = str(result.get("failure_reason"))

    if success:
        txn.amount_refunded_paise = int(txn.amount_refunded_paise or 0) + amount_paise
        if txn.amount_refunded_paise >= txn.amount:
            txn.payment_status = "REFUNDED"
        else:
            txn.payment_status = "PARTIALLY_REFUNDED"

    db.commit()
    db.refresh(row)
    return row


def refresh_refund_status(db: Session, settings: Settings, refund: PaymentRefund) -> PaymentRefund:
    if refund.status == "SUCCESS":
        return refund
    txn = db.get(PaymentTransaction, refund.payment_transaction_id)
    if not txn:
        raise HTTPException(status_code=404, detail="Payment transaction missing")
    adapter = adapter_for_transaction(db, settings, txn)
    if not hasattr(adapter, "fetch_refund_status"):
        return refund
    info = adapter.fetch_refund_status(
        gateway_payment_id=txn.gateway_transaction_id or "",
        gateway_refund_id=refund.gateway_refund_id or "",
    )
    if info.get("success"):
        refund.status = "SUCCESS"
        refund.gateway_response = {**(refund.gateway_response or {}), "refresh": info}
        delta = int(info.get("amount_paise") or refund.amount_paise)
        if int(txn.amount_refunded_paise or 0) < delta:
            txn.amount_refunded_paise = delta
        if txn.amount_refunded_paise >= txn.amount:
            txn.payment_status = "REFUNDED"
        else:
            txn.payment_status = "PARTIALLY_REFUNDED"
    elif info.get("failed"):
        refund.status = "FAILED"
        refund.failure_reason = str(info.get("failure_reason") or "Refund failed")
    refund.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(refund)
    return refund


def list_refunds_for_transaction(db: Session, txn_id: uuid.UUID, organization_id: uuid.UUID) -> list[PaymentRefund]:
    return list(
        db.scalars(
            select(PaymentRefund)
            .where(
                PaymentRefund.payment_transaction_id == txn_id,
                PaymentRefund.organization_id == organization_id,
            )
            .order_by(PaymentRefund.created_at.desc())
        ).all()
    )
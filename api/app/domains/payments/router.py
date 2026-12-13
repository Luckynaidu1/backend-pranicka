"""Payment gateway management, checkout, and webhooks."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.auth.deps import AuthContext
from app.core.auth.hotel import require_hotel_auth
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.db.models.payments import PaymentGatewayConfig
from app.domains.payments.schemas.gateway_schemas import (
    PaymentGatewayConnectIn,
    PaymentGatewayPublicOut,
    PaymentGatewayUpdateIn,
    PaymentInitiateIn,
    PaymentInitiateOut,
    PaymentRefundCreateIn,
    PaymentRefundOut,
    PaymentStatusOut,
    PaymentTransactionDetailOut,
    PaymentTransactionListOut,
    PaymentVerifyIn,
    TestConnectionOut,
)
from app.domains.payments.services import payment_refund_service as refund_svc
from app.domains.payments.services import gateway_config_service as gw_svc
from app.domains.payments.services import payment_service as pay_svc
from app.domains.payments.services.tenancy import resolve_property_scope
from app.platform.access.rbac import forbid_viewer_mutations

gateway_router = APIRouter(prefix="/payment-gateways", tags=["payment-gateways"])
payment_router = APIRouter(prefix="/payments", tags=["payments"])
webhook_router = APIRouter(prefix="/webhooks/payments", tags=["payment-webhooks"])


def _prop_external(prop) -> str | None:
    return prop.external_id if prop else None


@gateway_router.get("", response_model=list[PaymentGatewayPublicOut])
def list_payment_gateways(
    property_id: str | None = Query(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> list[PaymentGatewayPublicOut]:
    org_id, prop = resolve_property_scope(db, auth, property_id)
    rows = gw_svc.list_gateways(db, organization_id=org_id, property_uuid=prop.id if prop else None)
    return [gw_svc.to_public(r, _prop_external(prop)) for r in rows]


@gateway_router.post("", response_model=PaymentGatewayPublicOut)
def connect_payment_gateway(
    body: PaymentGatewayConnectIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> PaymentGatewayPublicOut:
    forbid_viewer_mutations(auth)
    org_id, prop = resolve_property_scope(db, auth, body.property_id)
    row = gw_svc.connect_gateway(
        db, settings, organization_id=org_id, property_uuid=prop.id if prop else None, body=body
    )
    return gw_svc.to_public(row, _prop_external(prop))


@gateway_router.put("/{gateway_id}", response_model=PaymentGatewayPublicOut)
def update_payment_gateway(
    gateway_id: uuid.UUID,
    body: PaymentGatewayUpdateIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> PaymentGatewayPublicOut:
    forbid_viewer_mutations(auth)
    org_id, _prop = resolve_property_scope(db, auth, None)
    row = gw_svc.get_gateway_for_org(db, gateway_id, org_id)
    row = gw_svc.update_gateway(db, settings, row, body)
    return gw_svc.to_public(row)


@gateway_router.delete("/{gateway_id}", status_code=204, response_class=Response)
def disconnect_payment_gateway(
    gateway_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> Response:
    forbid_viewer_mutations(auth)
    org_id, _ = resolve_property_scope(db, auth, None)
    row = gw_svc.get_gateway_for_org(db, gateway_id, org_id)
    gw_svc.disconnect_gateway(db, row)
    return Response(status_code=204)


@gateway_router.patch("/{gateway_id}/activate", response_model=PaymentGatewayPublicOut)
def activate_gateway(
    gateway_id: uuid.UUID,
    active: bool = Query(True),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> PaymentGatewayPublicOut:
    forbid_viewer_mutations(auth)
    org_id, _ = resolve_property_scope(db, auth, None)
    row = gw_svc.get_gateway_for_org(db, gateway_id, org_id)
    row = gw_svc.set_active(db, row, active)
    return gw_svc.to_public(row)


@gateway_router.patch("/{gateway_id}/default", response_model=PaymentGatewayPublicOut)
def default_gateway(
    gateway_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> PaymentGatewayPublicOut:
    forbid_viewer_mutations(auth)
    org_id, _ = resolve_property_scope(db, auth, None)
    row = gw_svc.get_gateway_for_org(db, gateway_id, org_id)
    row = gw_svc.set_default(db, row)
    return gw_svc.to_public(row)


@gateway_router.post("/{gateway_id}/test-connection", response_model=TestConnectionOut)
def test_gateway_connection(
    gateway_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> TestConnectionOut:
    forbid_viewer_mutations(auth)
    org_id, _ = resolve_property_scope(db, auth, None)
    row = gw_svc.get_gateway_for_org(db, gateway_id, org_id)
    ok, msg = gw_svc.test_gateway(settings, row)
    return TestConnectionOut(ok=ok, message=msg)


@payment_router.get("/gateways/active", response_model=list[PaymentGatewayPublicOut])
def list_active_checkout_gateways(
    property_id: str | None = Query(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> list[PaymentGatewayPublicOut]:
    org_id, prop = resolve_property_scope(db, auth, property_id)
    rows = [r for r in gw_svc.list_gateways(db, organization_id=org_id, property_uuid=prop.id if prop else None) if r.is_active]
    return [gw_svc.to_public(r, _prop_external(prop)) for r in rows]


@payment_router.post("/initiate", response_model=PaymentInitiateOut)
def initiate_checkout_payment(
    body: PaymentInitiateIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> PaymentInitiateOut:
    org_id, prop = resolve_property_scope(db, auth, body.property_id)
    return pay_svc.initiate_payment(
        db, settings, organization_id=org_id, property_row=prop, body=body
    )


@payment_router.post("/{transaction_id}/verify", response_model=PaymentStatusOut)
def verify_checkout_payment(
    transaction_id: uuid.UUID,
    body: PaymentVerifyIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> PaymentStatusOut:
    org_id, _ = resolve_property_scope(db, auth, None)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, org_id)
    return pay_svc.verify_payment(db, settings, txn, body)


@payment_router.get("/{transaction_id}/status", response_model=PaymentStatusOut)
def payment_status(
    transaction_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> PaymentStatusOut:
    org_id, _ = resolve_property_scope(db, auth, None)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, org_id)
    return pay_svc.transaction_to_status(txn)


@payment_router.get("/transactions", response_model=PaymentTransactionListOut)
def payment_transactions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None),
    gateway_name: str | None = Query(None),
    order_id: str | None = Query(None, description="Search transaction / order id"),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> PaymentTransactionListOut:
    from datetime import datetime, timezone

    org_id, _ = resolve_property_scope(db, auth, None)
    df = datetime.fromisoformat(date_from.replace("Z", "+00:00")) if date_from else None
    dt = datetime.fromisoformat(date_to.replace("Z", "+00:00")) if date_to else None
    rows, total = pay_svc.list_transactions(
        db,
        organization_id=org_id,
        page=page,
        page_size=page_size,
        status=status,
        gateway_name=gateway_name,
        order_id=order_id,
        date_from=df,
        date_to=dt,
    )
    return PaymentTransactionListOut(
        items=[pay_svc.transaction_to_status(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def _refund_out(row) -> PaymentRefundOut:
    return PaymentRefundOut(
        id=row.id,
        payment_transaction_id=row.payment_transaction_id,
        amount_paise=row.amount_paise,
        currency=row.currency,
        status=row.status,
        gateway_refund_id=row.gateway_refund_id,
        failure_reason=row.failure_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@payment_router.post("/{transaction_id}/refunds", response_model=PaymentRefundOut)
def create_payment_refund(
    transaction_id: uuid.UUID,
    body: PaymentRefundCreateIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> PaymentRefundOut:
    forbid_viewer_mutations(auth)
    org_id, _ = resolve_property_scope(db, auth, None)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, org_id)
    row = refund_svc.initiate_refund(
        db,
        settings,
        organization_id=org_id,
        txn=txn,
        amount_paise=body.amount_paise,
        idempotency_key=body.idempotency_key,
        created_by=auth.user_id,
    )
    return _refund_out(row)


@payment_router.get("/{transaction_id}/refunds", response_model=list[PaymentRefundOut])
def list_payment_refunds(
    transaction_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> list[PaymentRefundOut]:
    org_id, _ = resolve_property_scope(db, auth, None)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, org_id)
    rows = refund_svc.list_refunds_for_transaction(db, txn.id, org_id)
    return [_refund_out(r) for r in rows]


@payment_router.post("/refunds/{refund_id}/refresh", response_model=PaymentRefundOut)
def refresh_payment_refund(
    refund_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
    settings: Settings = Depends(get_settings),
) -> PaymentRefundOut:
    from app.db.models.payments import PaymentRefund

    org_id, _ = resolve_property_scope(db, auth, None)
    refund = db.get(PaymentRefund, refund_id)
    if not refund or refund.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Refund not found")
    row = refund_svc.refresh_refund_status(db, settings, refund)
    return _refund_out(row)


@payment_router.get("/transactions/{transaction_id}", response_model=PaymentTransactionDetailOut)
def payment_transaction_detail(
    transaction_id: uuid.UUID,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_hotel_auth),
) -> PaymentTransactionDetailOut:
    org_id, _ = resolve_property_scope(db, auth, None)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, org_id)
    return pay_svc.transaction_to_detail(txn)


def _webhook_for_gateway(gateway_name: str):
    async def handler(request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
        body = await request.body()
        signature = request.headers.get("X-Razorpay-Signature") or request.headers.get("X-VERIFY") or ""
        import json

        payload = json.loads(body.decode("utf-8") or "{}")
        gateway_order_id = (
            str(payload.get("ORDERID") or payload.get("orderId") or "")
            or str((payload.get("payload", {}).get("payment", {}).get("entity", {}) or {}).get("order_id") or "")
        )
        if not gateway_order_id:
            merchant_txn = str(payload.get("merchantTransactionId") or "")
            gateway_order_id = merchant_txn
        from sqlalchemy import select
        from app.db.models.payments import PaymentTransaction

        txn = db.scalar(select(PaymentTransaction).where(PaymentTransaction.gateway_order_id == gateway_order_id))
        if not txn:
            return {"ok": True}
        cfg = db.get(PaymentGatewayConfig, txn.gateway_config_id)
        from app.domains.payments.gateways.factory import build_gateway

        adapter = build_gateway(settings, cfg)
        if not adapter.verify_webhook_signature(body, signature):
            return {"ok": False}
        parsed = adapter.parse_webhook(payload if isinstance(payload, dict) else {})
        if parsed and parsed.success:
            if parsed.amount and parsed.amount != txn.amount:
                return {"ok": False}
            pay_svc.apply_verification(
                db,
                settings,
                txn,
                True,
                gateway_transaction_id=parsed.gateway_transaction_id,
                gateway_order_id=parsed.gateway_order_id,
                failure_reason=None,
                raw=parsed.raw,
            )
        return {"ok": True}

    return handler


for _name in ("paytm", "phonepe", "razorpay"):
    webhook_router.add_api_route(f"/{_name}", _webhook_for_gateway(_name), methods=["POST"])

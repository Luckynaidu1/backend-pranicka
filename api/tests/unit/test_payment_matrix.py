"""Payment gateway matrix — mocked providers and tenancy checks."""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.domains.payments.gateways.paytm_checksum import generate_checksum, verify_checksum
from app.domains.payments.gateways.phonepe_gateway import PhonePeGateway
from app.domains.payments.gateways.base import GatewayCredentials
from app.domains.payments.services.gateway_config_service import get_gateway_for_org
from app.domains.payments.services.gateway_resolve import resolve_gateway_for_checkout
from app.domains.payments.services.payment_order_amount import resolve_payable
from app.db.models.payments import PaymentGatewayConfig, PaymentTransaction
from app.core.config import Settings


def test_duplicate_initiation_idempotency_key_in_payment_service():
    from app.domains.payments.services import payment_service as pay_svc

    existing = PaymentTransaction(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        order_type="food_checkout",
        order_id="s1",
        gateway_config_id=uuid.uuid4(),
        gateway_name="razorpay",
        internal_transaction_id="txn_dup",
        amount=10000,
        currency="INR",
        payment_status="INITIATED",
        idempotency_key="idem-1",
        gateway_response_reference={"provider": "razorpay", "order_id": "ord_1"},
    )
    db = MagicMock()
    db.scalar.side_effect = lambda *_args, **_kwargs: existing
    from app.domains.payments.schemas.gateway_schemas import PaymentInitiateIn

    out = pay_svc.initiate_payment(
        db,
        Settings(DATABASE_URL="postgresql://x", ADMIN_API_KEY="x" * 32, INVITATION_TOKEN_PEPPER="x" * 32),
        organization_id=existing.organization_id,
        property_row=MagicMock(id=uuid.uuid4(), external_id="hotel-x"),
        body=PaymentInitiateIn(order_id="s1", order_type="food_checkout", idempotency_key="idem-1"),
    )
    assert out.transaction_id == existing.id


def test_cross_tenant_gateway_lookup():
    row = PaymentGatewayConfig(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        gateway_name="razorpay",
        merchant_id="mid",
        encrypted_credentials="",
    )
    db = MagicMock()
    db.get.return_value = row
    with pytest.raises(HTTPException) as exc:
        get_gateway_for_org(db, row.id, uuid.uuid4())
    assert exc.value.status_code == 404


def test_invalid_webhook_signature_phonepe():
    gw = PhonePeGateway(
        GatewayCredentials(
            merchant_id="MID",
            environment="test",
            secrets={"salt_key": "salt", "salt_index": "1"},
        )
    )
    assert gw.verify_webhook_signature(b'{"response":"x"}', "bad###1") is False


def test_paytm_checksum_invalid():
    params = {"ORDERID": "O1", "MID": "M1", "TXNAMOUNT": "1.00"}
    sig = generate_checksum(params, "secret-key-16byte")
    assert not verify_checksum(params, "wrong-key-16byte", sig)


def test_require_property_gateway_blocks_fallback():
    db = MagicMock()
    db.scalar.return_value = 0
    settings = Settings(
        DATABASE_URL="postgresql://x",
        ADMIN_API_KEY="x" * 32,
        INVITATION_TOKEN_PEPPER="x" * 32,
        PAYMENT_REQUIRE_PROPERTY_GATEWAY=True,
        PAYMENT_ALLOW_GLOBAL_RAZORPAY_FALLBACK=True,
        RAZORPAY_KEY_ID="rzp_test_x",
        RAZORPAY_KEY_SECRET="secret",
    )
    with patch("app.domains.payments.services.gateway_resolve.resolve_active_gateway", side_effect=HTTPException(404, "none")):
        with pytest.raises(HTTPException) as exc:
            resolve_gateway_for_checkout(
                db, settings, organization_id=uuid.uuid4(), property_uuid=uuid.uuid4(), gateway_name=None
            )
    assert exc.value.status_code == 404


def test_already_paid_food_order_blocks_amount():
    db = MagicMock()
    db.scalar.side_effect = [100, MagicMock(payment_status="SUCCESS")]  # inflight, paid
    with pytest.raises(HTTPException) as exc:
        resolve_payable(
            db,
            organization_id=uuid.uuid4(),
            property_row=MagicMock(external_id="h1", id=uuid.uuid4()),
            order_type="food_checkout",
            order_id="sess",
            food_cart_items=[{"name": "Tea", "quantity": 1, "priceInr": 100}],
        )
    assert exc.value.status_code == 409


@patch("app.domains.payments.services.payment_fulfillment.get_invite")
def test_guest_invite_fulfillment_sets_status(mock_get_invite):
    from app.domains.payments.services.payment_fulfillment import fulfill_payment_if_needed

    invite = MagicMock()
    invite.status = "awaiting_guest"
    mock_get_invite.return_value = invite
    txn = PaymentTransaction(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        order_type="guest_invite_booking",
        order_id="tok",
        gateway_config_id=uuid.uuid4(),
        gateway_name="razorpay",
        internal_transaction_id="txn",
        amount=50000,
        currency="INR",
        payment_status="SUCCESS",
    )
    db = MagicMock()
    fulfill_payment_if_needed(db, txn)
    assert invite.status == "paid_awaiting_guest"
import uuid
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.domains.payments.gateways.paytm_checksum import generate_checksum, verify_checksum
from app.domains.payments.services.payment_order_amount import resolve_food_checkout_amount
from app.domains.payments.services.payment_fulfillment import fulfill_payment_if_needed
from app.db.models.payments import PaymentTransaction


def test_paytm_checksum_roundtrip():
    key = "merchant_key_16b"
    params = {"mid": "MID123", "orderId": "ORD1", "txnAmount": {"value": "10.00", "currency": "INR"}}
    sig = generate_checksum(params, key)
    assert verify_checksum(params, key, sig)


def test_food_amount_requires_cart():
    db = MagicMock()
    with pytest.raises(HTTPException) as exc:
        from app.domains.payments.services.payment_order_amount import resolve_payable

        resolve_payable(
            db,
            organization_id=uuid.uuid4(),
            property_row=MagicMock(external_id="hotel-bengaluru"),
            order_type="food_checkout",
            order_id="sess1",
            food_cart_items=None,
        )
    assert exc.value.status_code == 400


def test_fulfillment_idempotent_food():
    txn = PaymentTransaction(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        order_type="food_checkout",
        order_id="sess-1",
        gateway_config_id=None,
        gateway_name="razorpay",
        internal_transaction_id="txn_test",
        amount=50000,
        currency="INR",
        payment_status="SUCCESS",
        fulfilled_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )
    db = MagicMock()
    fulfill_payment_if_needed(db, txn)
    db.commit.assert_not_called()


@patch("app.domains.payments.services.payment_fulfillment.mark_checkout_payment_verified")
def test_fulfillment_marks_food_checkout(mock_mark):
    txn = PaymentTransaction(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        order_type="food_checkout",
        order_id="sess-1",
        gateway_config_id=None,
        gateway_name="razorpay",
        internal_transaction_id="txn_test",
        gateway_transaction_id="pay_123",
        amount=50000,
        currency="INR",
        payment_status="SUCCESS",
        fulfilled_at=None,
    )
    db = MagicMock()
    fulfill_payment_if_needed(db, txn)
    mock_mark.assert_called_once()
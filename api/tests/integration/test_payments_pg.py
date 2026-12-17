"""Payment persistence and idempotency against a real PostgreSQL database."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models.hotel import HotelProperty
from app.db.models.payments import PaymentRefund, PaymentTransaction


@pytest.fixture
def tenant_property(db) -> HotelProperty:
    org_id = uuid.uuid4()
    prop = HotelProperty(
        organization_id=org_id,
        external_id=f"prop-{uuid.uuid4().hex[:8]}",
        name="Integration Test Hotel",
        city="Test",
    )
    db.add(prop)
    db.flush()
    return prop


def test_payment_initiation_persistence(db, tenant_property):
    txn = PaymentTransaction(
        organization_id=tenant_property.organization_id,
        property_id=tenant_property.id,
        order_type="hotel_reservation",
        order_id="res_test_1",
        gateway_name="razorpay",
        internal_transaction_id=f"txn_{uuid.uuid4().hex}",
        amount=50_000,
        currency="INR",
        payment_status="INITIATED",
    )
    db.add(txn)
    db.commit()
    row = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == txn.id))
    assert row is not None
    assert row.amount == 50_000


def test_duplicate_idempotency_key_rejected(db, tenant_property):
    key = f"idem-{uuid.uuid4().hex[:12]}"
    base = dict(
        organization_id=tenant_property.organization_id,
        property_id=tenant_property.id,
        order_type="food_checkout",
        order_id="sess-1",
        gateway_name="razorpay",
        amount=10_000,
        currency="INR",
        payment_status="INITIATED",
        idempotency_key=key,
    )
    db.add(PaymentTransaction(internal_transaction_id=f"txn_{uuid.uuid4().hex}", **base))
    db.flush()
    db.add(
        PaymentTransaction(
            internal_transaction_id=f"txn_{uuid.uuid4().hex}",
            **base,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_cross_tenant_transaction_not_visible(db, tenant_property):
    other_org = uuid.uuid4()
    txn = PaymentTransaction(
        organization_id=tenant_property.organization_id,
        property_id=tenant_property.id,
        order_type="hotel_booking",
        order_id="b1",
        gateway_name="razorpay",
        internal_transaction_id=f"txn_{uuid.uuid4().hex}",
        amount=25_000,
        currency="INR",
        payment_status="SUCCESS",
        gateway_transaction_id="pay_secret",
    )
    db.add(txn)
    db.flush()
    found = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.id == txn.id,
            PaymentTransaction.organization_id == other_org,
        )
    )
    assert found is None


def test_refund_row_audit_trail(db, tenant_property):
    txn = PaymentTransaction(
        organization_id=tenant_property.organization_id,
        property_id=tenant_property.id,
        order_type="hotel_booking",
        order_id="b2",
        gateway_name="razorpay",
        internal_transaction_id=f"txn_{uuid.uuid4().hex}",
        amount=30_000,
        currency="INR",
        payment_status="SUCCESS",
        gateway_transaction_id="pay_abc",
        amount_refunded_paise=10_000,
    )
    db.add(txn)
    db.flush()
    refund = PaymentRefund(
        payment_transaction_id=txn.id,
        organization_id=tenant_property.organization_id,
        amount_paise=10_000,
        currency="INR",
        status="SUCCESS",
        gateway_refund_id="rfnd_test",
    )
    db.add(refund)
    db.flush()
    assert db.scalar(select(PaymentRefund).where(PaymentRefund.id == refund.id)) is not None


def test_duplicate_refund_idempotency_key(db, tenant_property):
    txn = PaymentTransaction(
        organization_id=tenant_property.organization_id,
        order_type="generic",
        order_id="o1",
        gateway_name="razorpay",
        internal_transaction_id=f"txn_{uuid.uuid4().hex}",
        amount=5_000,
        currency="INR",
        payment_status="SUCCESS",
        gateway_transaction_id="pay_1",
    )
    db.add(txn)
    db.flush()
    key = f"refund-{uuid.uuid4().hex[:10]}"
    db.add(
        PaymentRefund(
            payment_transaction_id=txn.id,
            organization_id=tenant_property.organization_id,
            amount_paise=5_000,
            currency="INR",
            status="INITIATED",
            idempotency_key=key,
        )
    )
    db.flush()
    db.add(
        PaymentRefund(
            payment_transaction_id=txn.id,
            organization_id=tenant_property.organization_id,
            amount_paise=5_000,
            currency="INR",
            status="INITIATED",
            idempotency_key=key,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
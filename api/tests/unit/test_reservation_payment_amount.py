"""Server-side hotel_reservation payable resolution."""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.db.models.hotel import HotelProperty, HotelReservation
from app.db.models.payments import PaymentTransaction
from app.domains.payments.services.payment_order_amount import resolve_hotel_reservation_amount


def test_reservation_pending_online_amount_used(monkeypatch):
    org_id = uuid.uuid4()
    prop = HotelProperty(id=uuid.uuid4(), organization_id=org_id, external_id="p1", name="H")
    res = HotelReservation(
        property_id=prop.id,
        external_id="res_1",
        pending_online_advance_paise=25_000,
        total_amount="1000",
        advance_paid="0",
    )
    db = MagicMock()
    db.scalars.return_value.first.return_value = res
    db.scalar.return_value = None
    from app.domains.payments.services import payment_order_amount as mod

    monkeypatch.setattr(mod, "_inflight_gateway_paise", lambda *a, **k: 0)
    out = resolve_hotel_reservation_amount(
        db, organization_id=org_id, property_row=prop, reservation_external_id="res_1"
    )
    assert out.amount_paise == 25_000


def test_reservation_blocks_when_success_exists():
    org_id = uuid.uuid4()
    prop = HotelProperty(id=uuid.uuid4(), organization_id=org_id, external_id="p1", name="H")
    res = HotelReservation(property_id=prop.id, external_id="res_1", pending_online_advance_paise=5000)
    paid = PaymentTransaction(payment_status="SUCCESS")
    db = MagicMock()
    db.scalars.return_value.first.return_value = res
    db.scalar.return_value = paid
    with pytest.raises(HTTPException) as exc:
        resolve_hotel_reservation_amount(
            db, organization_id=org_id, property_row=prop, reservation_external_id="res_1"
        )
    assert exc.value.status_code == 409
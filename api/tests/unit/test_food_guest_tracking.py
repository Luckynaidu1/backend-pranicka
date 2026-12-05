"""Guest order tracker mapping."""

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from app.db.models.hotel import HotelFoodOrder
from app.domains.hotel.services.food_guest_tracking import (
    build_guest_order_track_payload,
    map_kitchen_status_to_tracking_phase,
    short_order_ref,
)
from app.domains.hotel.services.food_qr_sessions import FoodGuestContext


def test_map_kitchen_status_to_tracking_phase():
    assert map_kitchen_status_to_tracking_phase("placed") == "confirmed"
    assert map_kitchen_status_to_tracking_phase("preparing") == "preparing"
    assert map_kitchen_status_to_tracking_phase("served") == "delivered"
    assert map_kitchen_status_to_tracking_phase("cancelled") == "delivered"


def test_short_order_ref():
    assert short_order_ref("fo-abc123") == "ABC123"


def test_build_guest_order_track_payload_shape():
    row = HotelFoodOrder(
        external_id="fo-deadbeef",
        organization_id=uuid.uuid4(),
        property_id=uuid.uuid4(),
        property_external_id="branch-1",
        session_id="sess-1",
        session_code="AB12",
        items=[{"name": "Dosa", "quantity": 2, "priceInr": 120}],
        note="Razorpay: pay_123",
        total_inr=Decimal("240"),
        status="preparing",
        created_at=datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc),
        room_number="101",
        source="guest",
        guest_meta={"pickupOffsetMinutes": 15, "paymentMethod": "upi"},
    )
    ctx = FoodGuestContext(
        session_id="sess-1",
        session_code="AB12",
        organization_id=str(row.organization_id),
        property_external_id="branch-1",
        qr_token="qr-tok",
        room_id="r-1",
        room_number="101",
    )
    payload = build_guest_order_track_payload(None, ctx, row)  # type: ignore[arg-type]
    assert payload["orderId"] == "fo-deadbeef"
    assert payload["trackingPhase"] == "preparing"
    assert payload["paymentMethod"] == "upi"
    assert payload["items"][0]["name"] == "Dosa"
    assert payload["pickupAtLabel"]
    assert payload["shortOrderRef"] == "DEADBEEF"
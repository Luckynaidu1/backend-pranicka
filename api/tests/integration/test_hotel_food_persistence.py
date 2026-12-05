"""Smoke test: food order persistence helpers (no live Postgres required)."""

from app.domains.hotel.services.food_db import cart_items_match, order_to_api
from app.db.models.hotel import HotelFoodOrder
from decimal import Decimal
import uuid
from datetime import datetime, timezone


def test_order_to_api_shape():
    row = HotelFoodOrder(
        external_id="fo-abc",
        organization_id=uuid.uuid4(),
        property_id=uuid.uuid4(),
        property_external_id="branch-1",
        session_id="sess-1",
        session_code="ABC",
        items=[{"name": "Tea", "quantity": 1, "priceInr": 50}],
        note="",
        total_inr=Decimal("50"),
        status="placed",
        created_at=datetime.now(timezone.utc),
        source="guest",
    )
    api = order_to_api(row)
    assert api["id"] == "fo-abc"
    assert api["totalInr"] == 50.0
    assert api["items"][0]["name"] == "Tea"
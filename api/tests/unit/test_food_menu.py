from app.domains.hotel.services.food_menu import guest_visible_menu_rows


def test_guest_visible_menu_filters_unavailable_items():
    rows = [
        {"hotelId": "h1", "kind": "menu_category", "id": "m1"},
        {"hotelId": "h1", "kind": "category", "id": "c1"},
        {"hotelId": "h1", "kind": "item", "id": "i1", "available": True},
        {"hotelId": "h1", "kind": "item", "id": "i2", "available": False},
    ]
    out = guest_visible_menu_rows(rows, "h1")
    ids = {r["id"] for r in out}
    assert "m1" in ids and "c1" in ids and "i1" in ids and "i2" not in ids
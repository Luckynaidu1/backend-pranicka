from app.domains.hotel.services.pms_store_ops import expenditure_item_display_name


def test_expenditure_item_strips_inventory_suffixes():
    assert expenditure_item_display_name("bedsheets (Initial stock)") == "bedsheets"
    assert expenditure_item_display_name("water can (Restock)") == "water can"
    assert expenditure_item_display_name("soap (Refill)") == "soap"


def test_expenditure_item_normalizes_water_tanker():
    assert expenditure_item_display_name("Water Tanker (12,000 L) — KA-05") == "Water tanker"
    assert expenditure_item_display_name("Water tanker") == "Water tanker"
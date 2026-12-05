from app.domains.hotel.services.food_db import cart_items_match


def test_cart_items_match_same_lines():
    stored = [{"name": " Dosa ", "quantity": 2, "priceInr": 80}]
    submitted = [{"name": "dosa", "quantity": 2, "priceInr": 80}]
    assert cart_items_match(stored, submitted)


def test_cart_items_match_rejects_tamper():
    stored = [{"name": "Dosa", "quantity": 1, "priceInr": 80}]
    submitted = [{"name": "Dosa", "quantity": 1, "priceInr": 1}]
    assert not cart_items_match(stored, submitted)
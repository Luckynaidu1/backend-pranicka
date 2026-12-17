from app.domains.hotel.services.pms_store_ops import (
    MANUAL_EXPENSE_CATALOG,
    _compose_manual_note,
    expenditure_item_display_name,
)


def test_compose_manual_note_joins_fields():
    note = _compose_manual_note(
        "Paid via UPI",
        vendor="BESCOM",
        billing_period="Dec 2026",
        account_no="12345",
    )
    assert note is not None
    assert "BESCOM" in note
    assert "Dec 2026" in note
    assert "12345" in note
    assert "UPI" in note


def test_power_bill_catalog_entry():
    name, dept, source = MANUAL_EXPENSE_CATALOG["POWER_BILL"]
    assert name == "Power bill"
    assert dept == "Utilities"
    assert source == "MANUAL_UTILITY"


def test_expenditure_display_strips_suffixes_unchanged():
    assert expenditure_item_display_name("Power bill") == "Power bill"

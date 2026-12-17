import uuid
from types import SimpleNamespace

from app.domains.hotel.services.pms_store_ops import _expenditure_spend_buckets


def _row(**kwargs):
    defaults = {
        "source_type": "OTHER",
        "department": "General",
        "total_amount": "0",
        "source_ref_id": None,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_expenditure_buckets_partition_period_rows():
    inv_id = uuid.uuid4()
    linen_item = SimpleNamespace(section="LINEN")
    store_item = SimpleNamespace(section="STORE")
    rows = [
        _row(source_type="WATER_TANKER", department="Water Supply", total_amount="100"),
        _row(source_type="MANUAL_EXPENSE", department="General", total_amount="2000"),
        _row(
            source_type="INVENTORY_RESTOCK",
            department="Towels",
            total_amount="500",
            source_ref_id=inv_id,
        ),
    ]
    inv_map = {inv_id: linen_item}
    buckets = _expenditure_spend_buckets(rows, inv_map)
    assert buckets == {"water": 100.0, "linen": 500.0, "store": 0.0, "utilities": 2000.0}
    assert sum(buckets.values()) == 2600.0
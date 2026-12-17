"""Make water tanker log photos optional

Revision ID: e3f9a52d17b4
Revises: d2e8f41c06a9
"""
from __future__ import annotations

from alembic import op

revision = "e3f9a52d17b4"
down_revision = "d2e8f41c06a9"
branch_labels = None
depends_on = None

COLS = ("tanker_photo_url", "vehicle_photo_url", "before_level_photo_url", "after_level_photo_url")


def upgrade() -> None:
    for c in COLS:
        op.execute(f"ALTER TABLE hotel_pms_water_tanker_log ALTER COLUMN {c} DROP NOT NULL")


def downgrade() -> None:
    for c in COLS:
        op.execute(f"UPDATE hotel_pms_water_tanker_log SET {c} = '' WHERE {c} IS NULL")
        op.execute(f"ALTER TABLE hotel_pms_water_tanker_log ALTER COLUMN {c} SET NOT NULL")

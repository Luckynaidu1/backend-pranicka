"""hotel booking checked-in timestamp

Revision ID: a1b2c3d4e5f7
Revises: f7a8c9d0e1b2
"""
from __future__ import annotations

from alembic import op

revision = "a1b2c3d4e5f7"
down_revision = "f7a8c9d0e1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE hotel_bookings ADD COLUMN IF NOT EXISTS checked_in_at TIMESTAMPTZ"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE hotel_bookings DROP COLUMN IF EXISTS checked_in_at")
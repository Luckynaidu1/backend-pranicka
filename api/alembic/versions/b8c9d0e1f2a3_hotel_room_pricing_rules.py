"""hotel room pricing_rules JSONB

Revision ID: b8c9d0e1f2a3
Revises: a1b2c3d4e5f7
"""
from __future__ import annotations

from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a1b2c3d4e5f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_rooms
        ADD COLUMN IF NOT EXISTS pricing_rules JSONB NOT NULL DEFAULT '{}'::jsonb
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE hotel_rooms DROP COLUMN IF EXISTS pricing_rules")
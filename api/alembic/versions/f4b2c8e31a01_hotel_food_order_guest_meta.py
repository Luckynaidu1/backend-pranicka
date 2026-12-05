"""guest_meta on hotel_food_orders for tracker checkout context

Revision ID: f4b2c8e31a01
Revises: e2c7b1a90f44
"""
from __future__ import annotations

from alembic import op

revision = "f4b2c8e31a01"
down_revision = "e2c7b1a90f44"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_food_orders
          ADD COLUMN IF NOT EXISTS guest_meta jsonb NOT NULL DEFAULT '{}'::jsonb;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_food_orders
          DROP COLUMN IF EXISTS guest_meta;
        """
    )
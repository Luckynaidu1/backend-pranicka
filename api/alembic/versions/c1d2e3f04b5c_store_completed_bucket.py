"""STORE items use qty_in_washing as completed/empty bucket

Revision ID: c1d2e3f04b5c
Revises: b9d4f12a03c2
"""
from __future__ import annotations

from alembic import op

revision = "c1d2e3f04b5c"
down_revision = "b9d4f12a03c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # b9d4f12a03c2 added CHECK ((section = 'STORE' AND qty_in_washing = 0) OR section = 'LINEN')
    # which blocks the HK store "Completed" lifecycle. Keep total_master invariant only.
    op.execute(
        """
        ALTER TABLE hotel_pms_inventory_item
          DROP CONSTRAINT IF EXISTS hotel_pms_inventory_item_check1;

        ALTER TABLE hotel_pms_inventory_item
          DROP CONSTRAINT IF EXISTS hotel_pms_inventory_item_check2;

        ALTER TABLE hotel_pms_inventory_item
          DROP CONSTRAINT IF EXISTS hotel_pms_inventory_item_total_master_check;

        ALTER TABLE hotel_pms_inventory_item
          ADD CONSTRAINT hotel_pms_inventory_item_total_master_check
          CHECK (
            total_master = qty_in_use + qty_in_washing + qty_in_store + qty_damaged
          );
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_pms_inventory_item
          DROP CONSTRAINT IF EXISTS hotel_pms_inventory_item_total_master_check;

        ALTER TABLE hotel_pms_inventory_item
          ADD CONSTRAINT hotel_pms_inventory_item_check1
          CHECK (
            total_master = qty_in_use + qty_in_washing + qty_in_store + qty_damaged
          );

        ALTER TABLE hotel_pms_inventory_item
          ADD CONSTRAINT hotel_pms_inventory_item_check2
          CHECK (
            (section = 'STORE' AND qty_in_washing = 0)
            OR section = 'LINEN'
          );
        """
    )
"""Hotel PMS inventory items, ledger, activity

Revision ID: b9d4f12a03c2
Revises: a7c3e91f02b1
"""
from __future__ import annotations

from alembic import op

revision = "b9d4f12a03c2"
down_revision = "a7c3e91f02b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hotel_pms_inventory_item (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          property_id UUID NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          external_id VARCHAR(64) NOT NULL,
          section VARCHAR(16) NOT NULL CHECK (section IN ('LINEN', 'STORE')),
          category VARCHAR(120) NOT NULL DEFAULT '',
          item_name VARCHAR(200) NOT NULL,
          unit VARCHAR(32) NOT NULL DEFAULT 'Pcs',
          unit_cost NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (unit_cost >= 0),
          qty_in_store INTEGER NOT NULL DEFAULT 0 CHECK (qty_in_store >= 0),
          qty_in_use INTEGER NOT NULL DEFAULT 0 CHECK (qty_in_use >= 0),
          qty_in_washing INTEGER NOT NULL DEFAULT 0 CHECK (qty_in_washing >= 0),
          qty_damaged INTEGER NOT NULL DEFAULT 0 CHECK (qty_damaged >= 0),
          total_master INTEGER NOT NULL DEFAULT 0 CHECK (total_master >= 0),
          reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          UNIQUE (property_id, external_id),
          CHECK (
            total_master = qty_in_use + qty_in_washing + qty_in_store + qty_damaged
          ),
          CHECK (
            (section = 'STORE' AND qty_in_washing = 0)
            OR section = 'LINEN'
          )
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_pms_inventory_property_section
          ON hotel_pms_inventory_item (property_id, section);
        CREATE INDEX IF NOT EXISTS ix_hotel_pms_inventory_property_name
          ON hotel_pms_inventory_item (property_id, lower(item_name));

        CREATE TABLE IF NOT EXISTS hotel_pms_inventory_ledger (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          property_id UUID NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          item_id UUID NOT NULL REFERENCES hotel_pms_inventory_item(id) ON DELETE CASCADE,
          action_type VARCHAR(32) NOT NULL,
          quantity INTEGER NOT NULL CHECK (quantity > 0),
          unit_price NUMERIC(12,2) NOT NULL DEFAULT 0,
          total_expense NUMERIC(12,2) NOT NULL DEFAULT 0,
          note TEXT,
          from_bucket VARCHAR(16),
          to_bucket VARCHAR(16),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_pms_inventory_ledger_property_created
          ON hotel_pms_inventory_ledger (property_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS ix_hotel_pms_inventory_ledger_item
          ON hotel_pms_inventory_ledger (item_id, created_at DESC);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS hotel_pms_inventory_ledger;
        DROP TABLE IF EXISTS hotel_pms_inventory_item;
        """
    )
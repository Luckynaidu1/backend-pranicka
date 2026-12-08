"""Hotel PMS store ops — water tanker logs and expenditure ledger

Revision ID: a7c3e91f02b1
Revises: f4b2c8e31a01
"""
from __future__ import annotations

from alembic import op

revision = "a7c3e91f02b1"
down_revision = "f4b2c8e31a01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hotel_pms_water_tanker_log (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          property_id UUID NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          external_id VARCHAR(64) NOT NULL,
          arrival_at TIMESTAMPTZ NOT NULL,
          vendor_name VARCHAR(160) NOT NULL,
          vehicle_number VARCHAR(32) NOT NULL,
          capacity_liters INTEGER NOT NULL CHECK (capacity_liters > 0),
          tank_cap_liters INTEGER NOT NULL DEFAULT 40000 CHECK (tank_cap_liters > 0),
          before_pct NUMERIC(6,2) NOT NULL CHECK (before_pct >= 0 AND before_pct <= 100),
          after_pct NUMERIC(6,2) NOT NULL CHECK (after_pct >= 0 AND after_pct <= 100),
          CHECK (after_pct > before_pct),
          expected_pct_gain NUMERIC(8,3),
          actual_pct_gain NUMERIC(8,3),
          net_liters_added INTEGER,
          is_short_delivery BOOLEAN NOT NULL DEFAULT false,
          cost_amount NUMERIC(12,2) NOT NULL DEFAULT 0,
          tanker_photo_url TEXT NOT NULL,
          vehicle_photo_url TEXT NOT NULL,
          before_level_photo_url TEXT NOT NULL,
          after_level_photo_url TEXT NOT NULL,
          verified_by VARCHAR(80),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          UNIQUE (property_id, external_id)
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_pms_water_tanker_property_arrival
          ON hotel_pms_water_tanker_log (property_id, arrival_at DESC);

        CREATE TABLE IF NOT EXISTS hotel_pms_expenditure_ledger (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          property_id UUID NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          source_type VARCHAR(32) NOT NULL,
          source_ref_id UUID,
          occurred_at TIMESTAMPTZ NOT NULL,
          item_label VARCHAR(240) NOT NULL,
          department VARCHAR(80) NOT NULL,
          quantity NUMERIC(12,2) NOT NULL DEFAULT 1,
          unit_rate NUMERIC(12,2) NOT NULL DEFAULT 0,
          total_amount NUMERIC(12,2) NOT NULL DEFAULT 0,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_pms_expenditure_property_occurred
          ON hotel_pms_expenditure_ledger (property_id, occurred_at DESC);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS hotel_pms_expenditure_ledger;
        DROP TABLE IF EXISTS hotel_pms_water_tanker_log;
        """
    )
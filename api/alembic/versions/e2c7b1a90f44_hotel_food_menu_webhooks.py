"""hotel property food menus + razorpay webhook idempotency

Revision ID: e2c7b1a90f44
Revises: d1a4e8f92b10
"""
from __future__ import annotations

from alembic import op

revision = "e2c7b1a90f44"
down_revision = "d1a4e8f92b10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hotel_property_food_menus (
          property_id uuid PRIMARY KEY
            REFERENCES hotel_properties(id) ON DELETE CASCADE,
          organization_id uuid NOT NULL,
          rows jsonb NOT NULL DEFAULT '[]'::jsonb,
          updated_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE IF NOT EXISTS hotel_razorpay_webhook_events (
          event_id varchar(128) PRIMARY KEY,
          event_type varchar(64) NOT NULL,
          processed_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )


def downgrade() -> None:
    op.drop_table("hotel_razorpay_webhook_events")
    op.drop_table("hotel_property_food_menus")
"""hotel food orders, QR tokens, guest checkouts, guest invites (Postgres)

Revision ID: d1a4e8f92b10
Revises: b8e2a1c04f3d
"""
from __future__ import annotations

from alembic import op

revision = "d1a4e8f92b10"
down_revision = "b8e2a1c04f3d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hotel_food_qr_tokens (
          token varchar(64) PRIMARY KEY,
          organization_id uuid NOT NULL,
          property_id uuid NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          property_external_id varchar(64) NOT NULL,
          room_external_id varchar(64) NOT NULL,
          room_number varchar(16),
          label varchar(160) NOT NULL,
          active boolean NOT NULL DEFAULT true,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_food_qr_tokens_property_room
          ON hotel_food_qr_tokens (property_id, room_external_id) WHERE active = true;

        CREATE TABLE IF NOT EXISTS hotel_food_orders (
          external_id varchar(64) PRIMARY KEY,
          organization_id uuid NOT NULL,
          property_id uuid NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          property_external_id varchar(64) NOT NULL,
          session_id varchar(64) NOT NULL,
          session_code varchar(32) NOT NULL,
          items jsonb NOT NULL DEFAULT '[]'::jsonb,
          note text NOT NULL DEFAULT '',
          total_inr numeric(12,2) NOT NULL,
          status varchar(20) NOT NULL DEFAULT 'placed',
          created_at timestamptz NOT NULL DEFAULT now(),
          room_external_id varchar(64),
          room_number varchar(16),
          source varchar(16) NOT NULL DEFAULT 'guest',
          sale_name varchar(160),
          placed_by varchar(160)
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_food_orders_property_created
          ON hotel_food_orders (property_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS ix_hotel_food_orders_session
          ON hotel_food_orders (session_id);

        CREATE TABLE IF NOT EXISTS hotel_food_guest_checkouts (
          session_id varchar(64) PRIMARY KEY,
          organization_id uuid NOT NULL,
          property_id uuid NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          cart_items jsonb NOT NULL DEFAULT '[]'::jsonb,
          total_paise integer NOT NULL,
          razorpay_order_id varchar(64),
          razorpay_payment_id varchar(64),
          payment_verified boolean NOT NULL DEFAULT false,
          updated_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE IF NOT EXISTS hotel_guest_invites (
          token varchar(64) PRIMARY KEY,
          organization_id uuid NOT NULL,
          property_id uuid NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
          property_external_id varchar(64) NOT NULL,
          room_external_id varchar(64) NOT NULL,
          phone varchar(32) NOT NULL,
          check_in date NOT NULL,
          check_out date NOT NULL,
          invite_kind varchar(32) NOT NULL DEFAULT 'check_in',
          status varchar(32) NOT NULL DEFAULT 'awaiting_guest',
          booking_external_id varchar(64),
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_hotel_guest_invites_org
          ON hotel_guest_invites (organization_id);
        """
    )


def downgrade() -> None:
    op.drop_table("hotel_guest_invites")
    op.drop_table("hotel_food_guest_checkouts")
    op.drop_table("hotel_food_orders")
    op.drop_table("hotel_food_qr_tokens")
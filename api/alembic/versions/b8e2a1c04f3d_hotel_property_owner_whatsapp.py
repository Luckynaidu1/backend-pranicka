"""hotel property owner whatsapp notify table

Revision ID: b8e2a1c04f3d
Revises:
Create Date: 2025-12-03

Separate table so app DB roles without ALTER on hotel_properties can still migrate.
"""
from __future__ import annotations

from alembic import op

revision = "b8e2a1c04f3d"
down_revision = "c9596d893d1d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Idempotent: API may already have created this table via ensure_owner_notify_table.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hotel_property_owner_notify (
          property_id uuid PRIMARY KEY
            REFERENCES hotel_properties(id) ON DELETE CASCADE,
          whatsapp_primary varchar(32) NOT NULL DEFAULT '',
          whatsapp_secondary varchar(32) NOT NULL DEFAULT '',
          updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.drop_table("hotel_property_owner_notify")
"""link guest check-in invite to submitted guest

Revision ID: f7a8c9d0e1b2
Revises: d2e8f41c06a9
"""
from __future__ import annotations

from alembic import op

revision = "f7a8c9d0e1b2"
down_revision = "d2e8f41c06a9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE hotel_guest_invites ADD COLUMN IF NOT EXISTS guest_external_id varchar(64)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE hotel_guest_invites DROP COLUMN IF EXISTS guest_external_id")
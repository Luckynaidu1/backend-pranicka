"""check-in companion ID proofs and guest invite intake snapshot

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""
from __future__ import annotations

from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE hotel_bookings ADD COLUMN IF NOT EXISTS companion_id_proofs TEXT")
    op.execute("ALTER TABLE hotel_guest_invites ADD COLUMN IF NOT EXISTS intake_json TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE hotel_bookings DROP COLUMN IF EXISTS companion_id_proofs")
    op.execute("ALTER TABLE hotel_guest_invites DROP COLUMN IF EXISTS intake_json")
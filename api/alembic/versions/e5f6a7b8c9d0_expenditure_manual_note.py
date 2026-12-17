"""Manual utility / operating expenditure note on ledger

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""
from __future__ import annotations

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_pms_expenditure_ledger
          ADD COLUMN IF NOT EXISTS note VARCHAR(500);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_pms_expenditure_ledger DROP COLUMN IF EXISTS note;
        """
    )
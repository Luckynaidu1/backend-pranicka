"""Add canonical item_name on expenditure ledger for filters and reporting

Revision ID: d2e8f41c06a9
Revises: c1d2e3f04b5c
"""
from __future__ import annotations

from alembic import op

revision = "d2e8f41c06a9"
down_revision = "c1d2e3f04b5c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE hotel_pms_expenditure_ledger
          ADD COLUMN IF NOT EXISTS item_name VARCHAR(160);

        UPDATE hotel_pms_expenditure_ledger
        SET item_name = TRIM(
          REGEXP_REPLACE(
            item_label,
            ' \\(Initial stock\\)| \\(Restock\\)| \\(Refill\\)$',
            '',
            'g'
          )
        )
        WHERE item_name IS NULL;

        UPDATE hotel_pms_expenditure_ledger
        SET item_name = 'Water tanker'
        WHERE item_name IS NULL AND item_label LIKE 'Water Tanker%';

        UPDATE hotel_pms_expenditure_ledger
        SET item_name = item_label
        WHERE item_name IS NULL OR TRIM(item_name) = '';

        CREATE INDEX IF NOT EXISTS ix_hotel_pms_expenditure_property_item_name
          ON hotel_pms_expenditure_ledger (property_id, item_name);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP INDEX IF EXISTS ix_hotel_pms_expenditure_property_item_name;
        ALTER TABLE hotel_pms_expenditure_ledger DROP COLUMN IF EXISTS item_name;
        """
    )
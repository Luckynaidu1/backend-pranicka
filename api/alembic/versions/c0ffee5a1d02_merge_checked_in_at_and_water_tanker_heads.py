"""merge heads: hotel booking checked_in_at + water tanker / expenditure branch

Revision ID: c0ffee5a1d02
Revises: a1b2c3d4e5f7, be38a25640df
Create Date: 2026-12-18

Two migration branches were merged to main without a merge revision, so
`alembic upgrade head` failed with "Multiple head revisions". No schema change.
"""
from typing import Sequence, Union

revision: str = "c0ffee5a1d02"
down_revision: Union[str, Sequence[str], None] = ("a1b2c3d4e5f7", "be38a25640df")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

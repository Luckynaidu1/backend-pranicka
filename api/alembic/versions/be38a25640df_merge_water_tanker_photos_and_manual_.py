"""Merge water tanker photos and manual expenditure revisions

Revision ID: be38a25640df
Revises: e3f9a52d17b4, e5f6a7b8c9d0
Create Date: 2026-12-17 17:07:21.760776

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'be38a25640df'
down_revision: Union[str, None] = ('e3f9a52d17b4', 'e5f6a7b8c9d0')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
"""baseline — existing `platform` DB (stamp only, no DDL).

Autogenerate against the live DB produced destructive deltas (drop timestamps,
enum→varchar, index/FK churn). Full autogenerate output:
`alembic/drafts/c9596d893d1d_baseline_autogenerate.full.py`

Revision ID: c9596d893d1d
Revises:
Create Date: 2026-11-20 01:42:20.895545

"""
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "c9596d893d1d"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
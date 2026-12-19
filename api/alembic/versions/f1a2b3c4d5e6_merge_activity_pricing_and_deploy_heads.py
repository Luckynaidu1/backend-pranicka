"""merge c0ffee deploy fix head with activity log and room pricing branch"""

from alembic import op

revision = "f1a2b3c4d5e6"
down_revision = ("c0ffee5a1d02", "e2f3a4b7c8d9")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
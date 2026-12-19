"""guest invite offer_json (locked stay for WhatsApp links)"""

from alembic import op

revision = "c0d1e2f3a4b6"
down_revision = "be38a25640df"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE hotel_guest_invites ADD COLUMN IF NOT EXISTS offer_json TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE hotel_guest_invites DROP COLUMN IF EXISTS offer_json")
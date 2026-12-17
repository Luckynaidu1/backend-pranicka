"""Store room photos attached to hotel checkouts.

Revision ID: e9c1f6a84b32
Revises: f7a8c9d0e1b2
"""
from alembic import op
import sqlalchemy as sa

revision = "e9c1f6a84b32"
down_revision = "f7a8c9d0e1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hotel_checkout_photos",
        sa.Column("booking_id", sa.Uuid(), sa.ForeignKey("hotel_bookings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("content_type", sa.String(32), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("hotel_checkout_photos")

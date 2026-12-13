"""Reservation online advance + payment refunds.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hotel_reservations",
        sa.Column("pending_online_advance_paise", sa.Integer(), nullable=True),
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE payment_refund_status AS ENUM ('INITIATED', 'PENDING', 'SUCCESS', 'FAILED');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.create_table(
        "payment_refunds",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "payment_transaction_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payment_transactions.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="INR"),
        sa.Column("gateway_refund_id", sa.String(128), nullable=True, index=True),
        sa.Column("status", postgresql.ENUM(name="payment_refund_status", create_type=False), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=True, unique=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("gateway_response", postgresql.JSONB(), nullable=True),
        sa.Column("created_by", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.add_column(
        "payment_transactions",
        sa.Column("amount_refunded_paise", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("payment_transactions", "amount_refunded_paise")
    op.drop_table("payment_refunds")
    op.drop_column("hotel_reservations", "pending_online_advance_paise")
    op.execute("DROP TYPE IF EXISTS payment_refund_status")
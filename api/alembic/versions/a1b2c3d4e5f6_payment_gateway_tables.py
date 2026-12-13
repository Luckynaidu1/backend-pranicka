"""Payment gateway configs and transactions.

Revision ID: a1b2c3d4e5f6
Revises: e9c1f6a84b32
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "e9c1f6a84b32"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE payment_gateway_name AS ENUM ('paytm', 'phonepe', 'razorpay');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE payment_gateway_environment AS ENUM ('test', 'live');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE payment_gateway_connection_status AS ENUM ('connected', 'disconnected', 'error');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE payment_transaction_status AS ENUM (
            'INITIATED', 'PENDING', 'SUCCESS', 'FAILED', 'CANCELLED', 'REFUNDED', 'PARTIALLY_REFUNDED'
          );
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )

    gw_name = postgresql.ENUM("paytm", "phonepe", "razorpay", name="payment_gateway_name", create_type=False)
    gw_env = postgresql.ENUM("test", "live", name="payment_gateway_environment", create_type=False)
    gw_conn = postgresql.ENUM(
        "connected", "disconnected", "error", name="payment_gateway_connection_status", create_type=False
    )
    tx_status = postgresql.ENUM(
        "INITIATED",
        "PENDING",
        "SUCCESS",
        "FAILED",
        "CANCELLED",
        "REFUNDED",
        "PARTIALLY_REFUNDED",
        name="payment_transaction_status",
        create_type=False,
    )

    op.create_table(
        "payment_gateway_configs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=True),
        sa.Column("gateway_name", gw_name, nullable=False),
        sa.Column("merchant_id", sa.String(128), nullable=False, server_default=""),
        sa.Column("encrypted_credentials", sa.Text(), nullable=False, server_default=""),
        sa.Column("environment", gw_env, nullable=False, server_default="test"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("connection_status", gw_conn, nullable=False, server_default="disconnected"),
        sa.Column("last_connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "property_id", "gateway_name", name="uq_payment_gateway_configs_org_property_gateway"
        ),
    )
    op.create_index("ix_payment_gateway_configs_organization_id", "payment_gateway_configs", ["organization_id"])
    op.create_index("ix_payment_gateway_configs_property_id", "payment_gateway_configs", ["property_id"])

    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), sa.ForeignKey("hotel_properties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("order_type", sa.String(64), nullable=False, server_default="generic"),
        sa.Column("order_id", sa.String(128), nullable=False),
        sa.Column(
            "gateway_config_id",
            sa.Uuid(),
            sa.ForeignKey("payment_gateway_configs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("gateway_name", gw_name, nullable=False),
        sa.Column("internal_transaction_id", sa.String(64), nullable=False),
        sa.Column("gateway_transaction_id", sa.String(128), nullable=True),
        sa.Column("gateway_order_id", sa.String(128), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False, server_default="INR"),
        sa.Column("payment_method", sa.String(32), nullable=True),
        sa.Column("payment_status", tx_status, nullable=False, server_default="INITIATED"),
        sa.Column("gateway_response_reference", postgresql.JSONB(), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(64), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("internal_transaction_id", name="uq_payment_transactions_internal_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_payment_transactions_idempotency_key"),
    )
    op.create_index("ix_payment_transactions_organization_id", "payment_transactions", ["organization_id"])
    op.create_index("ix_payment_transactions_property_id", "payment_transactions", ["property_id"])
    op.create_index("ix_payment_transactions_order_id", "payment_transactions", ["order_id"])


def downgrade() -> None:
    op.drop_table("payment_transactions")
    op.drop_table("payment_gateway_configs")
    op.execute("DROP TYPE IF EXISTS payment_transaction_status")
    op.execute("DROP TYPE IF EXISTS payment_gateway_connection_status")
    op.execute("DROP TYPE IF EXISTS payment_gateway_environment")
    op.execute("DROP TYPE IF EXISTS payment_gateway_name")
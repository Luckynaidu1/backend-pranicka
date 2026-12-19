"""hotel staff activity log"""

from alembic import op

revision = "d1e2f3a4b7c8"
down_revision = "c0d1e2f3a4b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hotel_activity_logs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id UUID NOT NULL,
            property_id UUID NOT NULL REFERENCES hotel_properties(id) ON DELETE CASCADE,
            actor_user_id VARCHAR(64),
            actor_name VARCHAR(160) NOT NULL,
            actor_role VARCHAR(64) NOT NULL DEFAULT '',
            action VARCHAR(64) NOT NULL,
            summary TEXT NOT NULL,
            entity_type VARCHAR(32),
            entity_id VARCHAR(64),
            details JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_hotel_activity_logs_property_created
        ON hotel_activity_logs (property_id, created_at DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS hotel_activity_logs")
"""Add a back-side identity document for hotel guests."""

import sqlalchemy as sa
from alembic import op

revision = "b72a41e893fd"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hotel_guests", sa.Column("id_proof_document_back_name", sa.String(255)))
    op.add_column("hotel_guests", sa.Column("id_proof_document_back_data_url", sa.Text()))
    op.add_column("hotel_guests", sa.Column("id_proof_document_back_mime_type", sa.String(128)))


def downgrade() -> None:
    op.drop_column("hotel_guests", "id_proof_document_back_mime_type")
    op.drop_column("hotel_guests", "id_proof_document_back_data_url")
    op.drop_column("hotel_guests", "id_proof_document_back_name")

"""clinical_document_revisions

Revision ID: 3effd38024ab
Revises: 4c15f7046547
Create Date: 2026-12-23 16:43:23.536513

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3effd38024ab"
down_revision: str | Sequence[str] | None = "4c15f7046547"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE status ADD VALUE IF NOT EXISTS 'UNDER_REVIEW'")
    op.execute("""UPDATE appointments a SET status='UNDER_REVIEW'
        FROM consultations c WHERE a.id=c.appointment_id AND c.status='ENDED'
        AND a.status='COMPLETED' AND NOT EXISTS
        (SELECT 1 FROM clinical_documents d WHERE d.consultation_id=c.id AND d.status='APPROVED')""")
    op.create_table(
        "clinical_document_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("change_type", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["clinical_documents.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "version"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE appointments SET status='COMPLETED' WHERE status='UNDER_REVIEW'")
    op.execute("ALTER TYPE status RENAME TO status_with_review")
    op.execute(
        "CREATE TYPE status AS ENUM ('SCHEDULED','WAITING','IN_PROGRESS','COMPLETED','CANCELLED')"
    )
    op.execute(
        "ALTER TABLE appointments ALTER COLUMN status TYPE status USING status::text::status"
    )
    op.execute("DROP TYPE status_with_review")
    op.drop_table("clinical_document_revisions")

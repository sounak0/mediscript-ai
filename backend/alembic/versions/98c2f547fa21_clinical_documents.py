"""clinical_documents

Revision ID: 98c2f547fa21
Revises: 425336effa26
Create Date: 2026-12-23 14:57:23.572269

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "98c2f547fa21"
down_revision: str | Sequence[str] | None = "425336effa26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "clinical_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("consultation_id", sa.Uuid(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum("DRAFT", "UNDER_REVIEW", "APPROVED", name="documentstatus"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(status = 'APPROVED') = (approved_at IS NOT NULL) AND (status = 'APPROVED') = (approved_by IS NOT NULL)"
        ),
        sa.CheckConstraint("jsonb_typeof(content) = 'object'"),
        sa.CheckConstraint("version > 0"),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("consultation_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("clinical_documents")
    sa.Enum(name="documentstatus").drop(op.get_bind())

"""transcript_segments

Revision ID: 425336effa26
Revises: 3cfb5d2e5ff5
Create Date: 2026-12-23 14:43:57.826507

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "425336effa26"
down_revision: str | Sequence[str] | None = "3cfb5d2e5ff5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("consultation_id", sa.Uuid(), nullable=False),
        sa.Column("participant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "speaker_role",
            postgresql.ENUM("DOCTOR", "PATIENT", name="role", create_type=False),
            nullable=False,
        ),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("start_time_ms", sa.Integer(), nullable=False),
        sa.Column("end_time_ms", sa.Integer(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence_number > 0 AND trim(text) <> ''"),
        sa.CheckConstraint("start_time_ms >= 0 AND end_time_ms > start_time_ms"),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultations.id"],
        ),
        sa.ForeignKeyConstraint(
            ["participant_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("consultation_id", "participant_id", "sequence_number"),
        sa.UniqueConstraint("consultation_id", "start_time_ms", "participant_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("transcript_segments")

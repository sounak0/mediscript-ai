"""Evidence-backed quality evaluations."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "b23c501fe013"
down_revision = "a151c89b3001"


def upgrade() -> None:
    op.create_table(
        "consultation_evaluations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "consultation_id",
            sa.Uuid(),
            sa.ForeignKey("consultations.id"),
            nullable=False,
        ),
        sa.Column("overall_score", sa.Float()),
        sa.Column("evaluation_details", JSONB, nullable=False),
        sa.Column("evaluation_status", sa.String(), nullable=False),
        sa.Column("transcript_revision", sa.Integer(), nullable=False),
        sa.Column("model_name", sa.String(), nullable=False),
        sa.Column("prompt_version", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "consultation_id",
            "transcript_revision",
            "prompt_version",
            name="uq_evaluation_revision",
        ),
        sa.CheckConstraint("overall_score BETWEEN 0 AND 10"),
    )
    op.create_index(
        "ix_evaluation_queue",
        "consultation_evaluations",
        ["evaluation_status", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("consultation_evaluations")

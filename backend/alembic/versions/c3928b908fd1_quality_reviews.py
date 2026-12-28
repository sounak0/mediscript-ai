"""Append-only quality review decisions."""

import sqlalchemy as sa

from alembic import op

revision = "c3928b908fd1"
down_revision = "b23c501fe013"


def upgrade() -> None:
    op.create_table(
        "evaluation_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "evaluation_id",
            sa.Uuid(),
            sa.ForeignKey("consultation_evaluations.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("comment", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
    )


def downgrade() -> None:
    op.drop_table("evaluation_reviews")

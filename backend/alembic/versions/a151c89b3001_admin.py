"""Admin review permission and access history."""

import sqlalchemy as sa

from alembic import op

revision = "a151c89b3001"
down_revision = "84eb6f131010"


def upgrade() -> None:
    op.execute("ALTER TYPE role ADD VALUE IF NOT EXISTS 'ADMIN'")
    op.add_column(
        "users",
        sa.Column("can_review", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_table(
        "admin_access",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column(
            "accessed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    # PostgreSQL cannot remove an enum label without replacing the shared type.
    op.drop_table("admin_access")
    op.drop_column("users", "can_review")

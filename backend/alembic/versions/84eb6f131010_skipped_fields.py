"""Record only safe field names for partial or rejected drafts."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "84eb6f131010"
down_revision = "3effd38024ab"


def upgrade() -> None:
    op.add_column(
        "draft_runs",
        sa.Column("skipped_fields", JSONB, nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("draft_runs", "skipped_fields")

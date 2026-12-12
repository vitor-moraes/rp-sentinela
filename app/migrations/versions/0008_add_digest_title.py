"""digests: a title and a subtitle for each published digest

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE digests ADD COLUMN title TEXT NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE digests ADD COLUMN subtitle TEXT NOT NULL DEFAULT ''")


def downgrade() -> None:
    op.execute("ALTER TABLE digests DROP COLUMN IF EXISTS subtitle")
    op.execute("ALTER TABLE digests DROP COLUMN IF EXISTS title")

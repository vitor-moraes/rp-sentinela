"""acts.topics: the topics each act is about (see openspec gazette-topics spec)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # NULL means not classified; an empty array means classified with no topic.
    op.execute(
        """
        ALTER TABLE acts
            ADD COLUMN topics text[],
            ADD COLUMN topics_model text,
            ADD COLUMN topics_version text
        """
    )
    op.execute("CREATE INDEX acts_topics_idx ON acts USING gin (topics)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS acts_topics_idx")
    op.execute("ALTER TABLE acts DROP COLUMN IF EXISTS topics_version, DROP COLUMN IF EXISTS topics_model, DROP COLUMN IF EXISTS topics")

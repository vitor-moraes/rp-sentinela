"""topics on acts and news_articles: the shared topics each item is about

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("acts", "news_articles")


def upgrade() -> None:
    # NULL means not classified; an empty array means classified with no topic.
    for table in TABLES:
        op.execute(
            f"""
            ALTER TABLE {table}
                ADD COLUMN topics text[],
                ADD COLUMN topics_model text,
                ADD COLUMN topics_version text
            """
        )
        op.execute(f"CREATE INDEX {table}_topics_idx ON {table} USING gin (topics)")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP INDEX IF EXISTS {table}_topics_idx")
        op.execute(
            f"ALTER TABLE {table} DROP COLUMN IF EXISTS topics_version, "
            "DROP COLUMN IF EXISTS topics_model, DROP COLUMN IF EXISTS topics"
        )

"""agent_episodes: one episode per answered agent turn, recalled by similarity across sessions

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agent_episodes (
            id              bigserial PRIMARY KEY,
            session_id      text NOT NULL,
            created_at      timestamptz NOT NULL DEFAULT now(),
            question        text NOT NULL,
            excerpt         text NOT NULL,
            citations       text[] NOT NULL DEFAULT '{}',
            embedding       vector(1024) NOT NULL,
            embedding_model text NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX agent_episodes_session_idx ON agent_episodes (session_id)")
    op.execute("CREATE INDEX agent_episodes_embedding_hnsw_idx ON agent_episodes USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS agent_episodes")

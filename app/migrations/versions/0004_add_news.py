"""news_articles and news_chunks: ACidade ON articles, stored once by feed guid

Revision ID: 0004
Revises: 0002
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE news_articles (
            id            bigserial PRIMARY KEY,
            guid          text NOT NULL UNIQUE,
            url           text NOT NULL,
            title         text NOT NULL,
            published_at  timestamptz NOT NULL,
            categories    text[] NOT NULL DEFAULT '{}',
            body_text     text NOT NULL,
            ingested_at   timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE news_chunks (
            id               bigserial PRIMARY KEY,
            article_id       bigint NOT NULL REFERENCES news_articles (id) ON DELETE CASCADE,
            seq              integer NOT NULL,
            content          text NOT NULL,
            embedding        vector(1024) NOT NULL,
            embedding_model  text NOT NULL,
            UNIQUE (article_id, seq)
        )
        """
    )
    op.execute("CREATE INDEX news_chunks_embedding_hnsw_idx ON news_chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS news_chunks")
    op.execute("DROP TABLE IF EXISTS news_articles")

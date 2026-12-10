"""initial schema: editions, acts and chunks with pgvector

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute(
        """
        CREATE TABLE editions (
            cespro_id     text PRIMARY KEY,
            number        text NOT NULL,
            published_on  date NOT NULL,
            page_count    integer NOT NULL,
            is_extra      boolean NOT NULL DEFAULT false,
            pdf_url       text NOT NULL,
            pdf_path      text NOT NULL,
            ingested_at   timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX editions_published_on_idx ON editions (published_on)")

    op.execute(
        """
        CREATE TABLE acts (
            id          bigserial PRIMARY KEY,
            edition_id  text NOT NULL REFERENCES editions (cespro_id) ON DELETE CASCADE,
            seq         integer NOT NULL,
            section     text,
            department  text,
            act_type    text NOT NULL,
            title       text NOT NULL,
            page_start  integer NOT NULL,
            page_end    integer NOT NULL,
            content     text NOT NULL,
            UNIQUE (edition_id, seq)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE chunks (
            id               bigserial PRIMARY KEY,
            act_id           bigint NOT NULL REFERENCES acts (id) ON DELETE CASCADE,
            edition_id       text NOT NULL REFERENCES editions (cespro_id) ON DELETE CASCADE,
            seq              integer NOT NULL,
            content          text NOT NULL,
            embedding        vector(1024) NOT NULL,
            embedding_model  text NOT NULL,
            UNIQUE (act_id, seq)
        )
        """
    )
    op.execute("CREATE INDEX chunks_edition_id_idx ON chunks (edition_id)")
    op.execute(
        "CREATE INDEX chunks_embedding_hnsw_idx ON chunks USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chunks")
    op.execute("DROP TABLE IF EXISTS acts")
    op.execute("DROP TABLE IF EXISTS editions")
    # The extension is left installed: other database objects may depend on it.

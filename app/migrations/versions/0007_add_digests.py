"""digests (published topic summaries) and digest_runs (the review queue's bookkeeping)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE digests (
            id           BIGSERIAL PRIMARY KEY,
            run_id       TEXT NOT NULL,
            topic        TEXT NOT NULL,
            since_date   DATE NOT NULL,
            until_date   DATE NOT NULL,
            text         TEXT NOT NULL,
            citations    TEXT[] NOT NULL,
            score        SMALLINT NOT NULL CHECK (score BETWEEN 0 AND 5),
            failed       TEXT[] NOT NULL DEFAULT '{}',
            status       TEXT NOT NULL DEFAULT 'published' CHECK (status IN ('published', 'unpublished')),
            published_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            unpublished_at     TIMESTAMPTZ,
            unpublished_reason TEXT,
            CHECK (until_date >= since_date)
        )
        """
    )
    op.execute("CREATE INDEX digests_topic_window_idx ON digests (topic, since_date, until_date)")
    op.execute(
        """
        CREATE TABLE digest_runs (
            run_id      TEXT PRIMARY KEY,
            topic       TEXT NOT NULL,
            since_date  DATE NOT NULL,
            until_date  DATE NOT NULL,
            status      TEXT NOT NULL CHECK (status IN ('running', 'awaiting_review', 'published', 'refused', 'empty', 'error')),
            articles    INTEGER NOT NULL DEFAULT 0,
            score       SMALLINT,
            failed      TEXT[] NOT NULL DEFAULT '{}',
            rewrites    SMALLINT NOT NULL DEFAULT 0,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX digest_runs_pending_idx ON digest_runs (status) WHERE status = 'awaiting_review'")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS digest_runs")
    op.execute("DROP TABLE IF EXISTS digests")

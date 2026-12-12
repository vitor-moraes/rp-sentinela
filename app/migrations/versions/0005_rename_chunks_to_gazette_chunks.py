"""rename chunks to gazette_chunks, to match news_chunks

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (old name, new name) for the table's own indexes, constraints and sequence.
RENAMES = [
    ("chunks_edition_id_idx", "gazette_chunks_edition_id_idx"),
    ("chunks_embedding_hnsw_idx", "gazette_chunks_embedding_hnsw_idx"),
    ("chunks_pkey", "gazette_chunks_pkey"),
    ("chunks_act_id_seq_key", "gazette_chunks_act_id_seq_key"),
    ("chunks_id_seq", "gazette_chunks_id_seq"),
]


def upgrade() -> None:
    op.execute("ALTER TABLE chunks RENAME TO gazette_chunks")
    for old, new in RENAMES:
        op.execute(f"ALTER INDEX IF EXISTS {old} RENAME TO {new}")
    op.execute("ALTER SEQUENCE IF EXISTS chunks_id_seq RENAME TO gazette_chunks_id_seq")


def downgrade() -> None:
    for old, new in RENAMES:
        op.execute(f"ALTER INDEX IF EXISTS {new} RENAME TO {old}")
    op.execute("ALTER TABLE gazette_chunks RENAME TO chunks")

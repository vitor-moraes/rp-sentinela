"""Postgres access for ingestion. The schema lives in ``app/migrations``."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from rag.config import get_settings
from rag.ingestion.download import Edition


def connect(url: str | None = None) -> psycopg.Connection:
    conn = psycopg.connect(url or get_settings().database_url)
    register_vector(conn)
    return conn


def edition_exists(conn: psycopg.Connection, cespro_id: str) -> bool:
    row = conn.execute("SELECT 1 FROM editions WHERE cespro_id = %s", (cespro_id,)).fetchone()
    return row is not None


def delete_edition(conn: psycopg.Connection, cespro_id: str) -> None:
    """Remove an edition; its acts and chunks go with it (ON DELETE CASCADE)."""
    conn.execute("DELETE FROM editions WHERE cespro_id = %s", (cespro_id,))


def insert_edition(conn: psycopg.Connection, edition: Edition, pdf_path: Path) -> None:
    conn.execute(
        """
        INSERT INTO editions (cespro_id, number, published_on, page_count, is_extra, pdf_url, pdf_path)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            edition.cespro_id, edition.number, edition.published_on, edition.page_count,
            edition.is_extra, edition.pdf_url, str(pdf_path),
        ),
    )  # fmt: skip


def insert_act(
    conn: psycopg.Connection,
    edition_id: str,
    *,
    seq: int,
    section: str | None,
    department: str | None,
    act_type: str,
    title: str,
    page_start: int,
    page_end: int,
    content: str,
) -> int:
    row = conn.execute(
        """
        INSERT INTO acts (edition_id, seq, section, department, act_type, title,
                          page_start, page_end, content)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (edition_id, seq, section, department, act_type, title, page_start, page_end, content),
    ).fetchone()
    assert row is not None
    return int(row[0])


def insert_chunks(
    conn: psycopg.Connection,
    edition_id: str,
    act_id: int,
    contents: Sequence[str],
    vectors: np.ndarray,
    model: str,
) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO chunks (act_id, edition_id, seq, content, embedding, embedding_model)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            [
                (act_id, edition_id, seq, content, vector, model)
                for seq, (content, vector) in enumerate(zip(contents, vectors, strict=True))
            ],
        )

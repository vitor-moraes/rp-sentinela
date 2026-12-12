"""Postgres access for ingestion. The schema lives in ``app/migrations``."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from sentinela.config import get_settings
from sentinela.ingestion.awards import AwardRecord
from sentinela.ingestion.download import Edition


def connect(url: str | None = None) -> psycopg.Connection:
    conn = psycopg.connect(url or get_settings().database_url)
    register_vector(conn)
    return conn


def connect_read_only(url: str | None = None) -> psycopg.Connection:
    """A connection on which Postgres refuses every write (used by the MCP servers).

    The session default makes each transaction read-only, so INSERT, UPDATE, DELETE
    and DDL fail with ``cannot execute ... in a read-only transaction``. Autocommit,
    so each call sees fresh data and a failed statement does not block the next.
    """
    conn = psycopg.connect(
        url or get_settings().database_url,
        options="-c default_transaction_read_only=on",
        autocommit=True,
    )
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
    topics: list[str] | None = None,
    topics_model: str | None = None,
    topics_version: str | None = None,
) -> int:
    row = conn.execute(
        """
        INSERT INTO acts (edition_id, seq, section, department, act_type, title,
                          page_start, page_end, content, topics, topics_model, topics_version)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (edition_id, seq, section, department, act_type, title, page_start, page_end, content,
         topics, topics_model, topics_version),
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
            INSERT INTO gazette_chunks (act_id, edition_id, seq, content, embedding, embedding_model)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            [
                (act_id, edition_id, seq, content, vector, model)
                for seq, (content, vector) in enumerate(zip(contents, vectors, strict=True))
            ],
        )


def insert_awards(
    conn: psycopg.Connection, edition_id: str, act_id: int, awards: Sequence[AwardRecord]
) -> None:
    """Store the award records of one act and their items (same transaction as the caller's)."""
    for award in awards:
        award_id = conn.execute(
            """
            INSERT INTO awards (act_id, edition_id, seq, modality, tender_number, process_number,
                                object, buyer, act_date, price_registration, supplier_name,
                                cnpj, total, totals_match)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                act_id, edition_id, award.seq, award.modality, award.tender_number,
                award.process_number, award.object, award.buyer, award.act_date,
                award.price_registration, award.supplier_name, award.cnpj, award.total,
                award.totals_match,
            ),
        ).fetchone()
        assert award_id is not None
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO award_items (award_id, seq, lot, item, quantity, brand, unit_price, total)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (award_id[0], i.seq, i.lot, i.item, i.quantity, i.brand, i.unit_price, i.total)
                    for i in award.items
                ],
            )


def known_news_guids(conn: psycopg.Connection) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT guid FROM news_articles")
        return {row[0] for row in cur.fetchall()}


def insert_news_article(
    conn: psycopg.Connection,
    *,
    guid: str,
    url: str,
    title: str,
    published_at: datetime,
    categories: Sequence[str],
    body_text: str,
    topics: Sequence[str] | None = None,
    topics_model: str | None = None,
    topics_version: str | None = None,
) -> int:
    """Insert one article; ``topics`` None means not classified, [] means no topic."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO news_articles
                (guid, url, title, published_at, categories, body_text, topics, topics_model, topics_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (guid, url, title, published_at, list(categories), body_text,
             None if topics is None else list(topics), topics_model, topics_version),
        )  # fmt: skip
        return cur.fetchone()[0]


def unlabeled_news(conn: psycopg.Connection, version: str) -> list[tuple[int, str, list[str], str]]:
    """(id, title, categories, body) of stored articles with no topics, or topics from another version."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, title, categories, body_text FROM news_articles"
            " WHERE topics IS NULL OR topics_version IS DISTINCT FROM %s ORDER BY id",
            (version,),
        )
        return [(i, t, list(c or []), b) for i, t, c, b in cur.fetchall()]


def set_news_topics(
    conn: psycopg.Connection, article_id: int, topics: Sequence[str], model: str, version: str
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE news_articles SET topics = %s, topics_model = %s, topics_version = %s WHERE id = %s",
            (list(topics), model, version, article_id),
        )


def insert_news_chunks(
    conn: psycopg.Connection,
    article_id: int,
    contents: Sequence[str],
    vectors: np.ndarray,
    model: str,
) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO news_chunks (article_id, seq, content, embedding, embedding_model)
            VALUES (%s, %s, %s, %s, %s)
            """,
            [
                (article_id, seq, content, vector, model)
                for seq, (content, vector) in enumerate(zip(contents, vectors, strict=True))
            ],
        )


def news_bodies(conn: psycopg.Connection) -> list[tuple[int, str]]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, body_text FROM news_articles ORDER BY id")
        return [(row[0], row[1]) for row in cur.fetchall()]


def replace_news_text(
    conn: psycopg.Connection,
    article_id: int,
    body_text: str,
    contents: Sequence[str],
    vectors: np.ndarray,
    model: str,
) -> None:
    """Replace an article's text and its chunks in place (the article id and URL stay)."""
    with conn.cursor() as cur:
        cur.execute("UPDATE news_articles SET body_text = %s WHERE id = %s", (body_text, article_id))
        cur.execute("DELETE FROM news_chunks WHERE article_id = %s", (article_id,))
    insert_news_chunks(conn, article_id, contents, vectors, model)

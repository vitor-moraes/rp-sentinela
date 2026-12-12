"""Digest storage: the published rows and the review queue's run bookkeeping.

Writes live here, not in the MCP server, so the rules (topic keys, window length, citations) hold
however the call arrives. The server opens a writable connection only for the two write functions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import psycopg

from sentinela import topics
from sentinela.errors import QueryError
from sentinela.gazette.queries import MAX_LIST_DAYS, check_range, parse_date

MAX_DIGEST_LIST = 50
STATUSES = ("published", "unpublished")


@dataclass(frozen=True)
class Digest:
    id: int
    run_id: str
    topic: str
    since: date
    until: date
    title: str
    subtitle: str
    text: str
    citations: list[str]
    score: int
    failed: list[str]
    status: str
    published_at: str


def _window(since: date | str | None, until: date | str | None) -> tuple[date, date]:
    start, end = parse_date(since, "since"), parse_date(until, "until")
    if start is None or end is None:
        raise QueryError("since and until are required")
    check_range(start, end)
    if (end - start).days + 1 > MAX_LIST_DAYS:
        raise QueryError(f"the window is longer than {MAX_LIST_DAYS} days")
    return start, end


MAX_TITLE = 200
MAX_SUBTITLE = 300


def publish(
    conn: psycopg.Connection,
    *,
    run_id: str,
    topic: str,
    since: date | str,
    until: date | str,
    title: str,
    subtitle: str,
    text: str,
    citations: list[str],
    score: int,
    failed: list[str],
) -> int:
    key = topics.check_topic(topic)
    if key is None:
        raise QueryError("a topic is required")
    if not title.strip() or len(title) > MAX_TITLE:
        raise QueryError(f"the title is required and at most {MAX_TITLE} characters")
    if not subtitle.strip() or len(subtitle) > MAX_SUBTITLE:
        raise QueryError(f"the subtitle is required and at most {MAX_SUBTITLE} characters")
    start, end = _window(since, until)
    if not text.strip():
        raise QueryError("the digest text is empty")
    if not citations:
        raise QueryError("a digest must cite at least one article")
    if not 0 <= score <= 5:
        raise QueryError("the score must be between 0 and 5")
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO digests (run_id, topic, since_date, until_date, title, subtitle, text, citations, score, failed)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (run_id, key, start, end, title.strip(), subtitle.strip(), text, citations, score, failed),
        )
        return cur.fetchone()[0]


def unpublish(conn: psycopg.Connection, digest_id: int, reason: str) -> None:
    if not reason.strip():
        raise QueryError("a reason is required to unpublish a digest")
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE digests SET status = 'unpublished', unpublished_at = now(), unpublished_reason = %s
            WHERE id = %s AND status = 'published'
            """,
            (reason, digest_id),
        )
        if cur.rowcount == 0:
            raise QueryError(f"no published digest with id {digest_id}")


def _row(row: tuple[Any, ...]) -> Digest:
    return Digest(
        id=row[0], run_id=row[1], topic=row[2], since=row[3], until=row[4], title=row[5], subtitle=row[6],
        text=row[7], citations=row[8], score=row[9], failed=row[10], status=row[11], published_at=row[12].isoformat(),
    )


_COLUMNS = "id, run_id, topic, since_date, until_date, title, subtitle, text, citations, score, failed, status, published_at"


def get(conn: psycopg.Connection, digest_id: int) -> Digest:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_COLUMNS} FROM digests WHERE id = %s", (digest_id,))
        row = cur.fetchone()
    if row is None:
        raise QueryError(f"no digest with id {digest_id}")
    return _row(row)


def list_digests(
    conn: psycopg.Connection,
    *,
    topic: str | None = None,
    status: str = "published",
    since: date | str | None = None,
    until: date | str | None = None,
    limit: int = 20,
) -> list[Digest]:
    if status not in STATUSES:
        raise QueryError(f"status must be one of: {', '.join(STATUSES)}")
    if not 1 <= limit <= MAX_DIGEST_LIST:
        raise QueryError(f"limit must be between 1 and {MAX_DIGEST_LIST}")
    key = topics.check_topic(topic)
    clauses, params = ["status = %s"], [status]
    if key is not None:
        clauses.append("topic = %s")
        params.append(key)
    if since is not None or until is not None:
        start, end = _window(since, until)
        clauses.append("since_date >= %s AND until_date <= %s")
        params += [start, end]
    params.append(limit)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLUMNS} FROM digests WHERE {' AND '.join(clauses)} ORDER BY published_at DESC, id DESC LIMIT %s",
            params,
        )
        return [_row(r) for r in cur.fetchall()]


RUN_FIELDS = ("status", "articles", "score", "failed", "rewrites")


def record_run(conn: psycopg.Connection, run_id: str, topic: str, since: date | str, until: date | str, fields: dict[str, Any]) -> None:
    """Create or update a run's row in the review queue. Only known columns can be set."""
    start, end = _window(since, until)
    values = {k: v for k, v in fields.items() if k in RUN_FIELDS}
    columns = ["run_id", "topic", "since_date", "until_date", *values]
    placeholders = ", ".join(["%s"] * len(columns))
    updates = ", ".join(f"{k} = EXCLUDED.{k}" for k in [*values, "updated_at"]) if values else "updated_at = now()"
    with conn.cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO digest_runs ({', '.join(columns)}, updated_at)
            VALUES ({placeholders}, now())
            ON CONFLICT (run_id) DO UPDATE SET {updates}
            """,
            [run_id, topic, start, end, *values.values()],
        )


def pending_runs(conn: psycopg.Connection) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT run_id, topic, since_date, until_date, score, failed, rewrites, updated_at
            FROM digest_runs WHERE status = 'awaiting_review' ORDER BY updated_at
            """
        )
        return [
            {"run_id": r[0], "topic": r[1], "since": r[2].isoformat(), "until": r[3].isoformat(),
             "score": r[4], "failed": r[5], "rewrites": r[6], "updated_at": r[7].isoformat()}
            for r in cur.fetchall()
        ]

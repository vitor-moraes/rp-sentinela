"""Read queries by topic across both sources: what the press and the gazette say about one topic.

Plain functions over a read-only connection, so the MCP server and the daily digest can
call the same code. Acts and articles are returned in separate lists, never merged: an
official publication and a press story are different kinds of source.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg
from pydantic import BaseModel

from sentinela import topics
from sentinela.errors import QueryError
from sentinela.gazette import queries as gazette
from sentinela.gazette.queries import ActList, ActRef, check_range, parse_date, with_topics
from sentinela.news import queries as news
from sentinela.news.queries import NewsList

MAX_WINDOW_DAYS = 31
MAX_ITEMS = 50
DEFAULT_ITEMS = 20


class TopicInfo(BaseModel):
    key: str
    label: str
    description: str
    acts: int | None = None  # None when no window was given
    articles: int | None = None


class TopicList(BaseModel):
    topics: list[TopicInfo]
    since: date | None = None
    until: date | None = None
    unclassified_acts: int | None = None
    unclassified_articles: int | None = None


class TopicItems(BaseModel):
    topic: str
    since: date
    until: date
    acts: ActList
    articles: NewsList


def _window(since: date | str | None, until: date | str | None) -> tuple[date, date] | None:
    """A checked window, None when no window was asked; both dates together or neither."""
    since_d, until_d = parse_date(since, "since"), parse_date(until, "until")
    if since_d is None and until_d is None:
        return None
    if since_d is None or until_d is None:
        raise QueryError("since and until are needed together (YYYY-MM-DD)")
    check_range(since_d, until_d)
    if (until_d - since_d).days + 1 > MAX_WINDOW_DAYS:
        raise QueryError(f"the window is at most {MAX_WINDOW_DAYS} days")
    return since_d, until_d


def _count_by_topic(conn: psycopg.Connection, sql: str, params: dict[str, Any]) -> dict[str, int]:
    return {key: int(count) for key, count in conn.execute(sql, params).fetchall()}


def list_topics(
    conn: psycopg.Connection, since: date | str | None = None, until: date | str | None = None
) -> TopicList:
    window = _window(since, until)
    if window is None:
        return TopicList(topics=[TopicInfo(key=t.key, label=t.label, description=t.description) for t in topics.TOPICS])
    since_d, until_d = window
    params = {"since": since_d, "until": until_d, "topic": None}
    acts_by_topic = _count_by_topic(conn, """
        SELECT t, count(*) FROM acts a JOIN editions e ON e.cespro_id = a.edition_id,
             unnest(a.topics) AS t
        WHERE e.published_on BETWEEN %(since)s AND %(until)s
        GROUP BY t
    """, params)  # fmt: skip
    articles_by_topic = _count_by_topic(conn, f"""
        SELECT t, count(*) FROM news_articles a, unnest(a.topics) AS t
        WHERE {news._window_sql()}
        GROUP BY t
    """, params)  # fmt: skip
    unclassified_acts, unclassified_articles = conn.execute(f"""
        SELECT
          (SELECT count(*) FROM acts a JOIN editions e ON e.cespro_id = a.edition_id
             WHERE e.published_on BETWEEN %(since)s AND %(until)s AND a.topics IS NULL),
          (SELECT count(*) FROM news_articles a WHERE {news._window_sql()} AND a.topics IS NULL)
    """, params).fetchone()  # fmt: skip
    return TopicList(
        topics=[
            TopicInfo(
                key=t.key, label=t.label, description=t.description,
                acts=acts_by_topic.get(t.key, 0), articles=articles_by_topic.get(t.key, 0),
            )
            for t in topics.TOPICS
        ],
        since=since_d, until=until_d,
        unclassified_acts=int(unclassified_acts), unclassified_articles=int(unclassified_articles),
    )


def _check_items(limit: int, offset: int) -> None:
    if not isinstance(limit, int) or not 1 <= limit <= MAX_ITEMS:
        raise QueryError(f"limit must be between 1 and {MAX_ITEMS}, got {limit}")
    if not isinstance(offset, int) or offset < 0:
        raise QueryError(f"offset must be 0 or more, got {offset}")


def _acts_of_topic(
    conn: psycopg.Connection, topic: str, since: date, until: date, limit: int, offset: int
) -> ActList:
    params = {"topic": topic, "since": since, "until": until, "limit": limit, "offset": offset}
    where = """
        e.published_on BETWEEN %(since)s AND %(until)s
        AND a.topics @> ARRAY[%(topic)s]::text[]
    """
    rows = conn.execute(
        f"SELECT {gazette._REF_COLUMNS}, count(*) OVER () FROM acts a "
        f"JOIN editions e ON e.cespro_id = a.edition_id WHERE {where} "
        "ORDER BY e.published_on DESC, e.number DESC, a.seq DESC LIMIT %(limit)s OFFSET %(offset)s",
        params,
    ).fetchall()
    if rows:
        total = int(rows[0][7])
    else:
        total = int(conn.execute(
            f"SELECT count(*) FROM acts a JOIN editions e ON e.cespro_id = a.edition_id WHERE {where}",
            params,
        ).fetchone()[0])  # fmt: skip
    refs: list[ActRef] = with_topics(conn, [gazette._ref(r) for r in rows])
    return ActList(acts=refs, total=total, limit=limit, offset=offset)


def topic_items(
    conn: psycopg.Connection,
    topic: str | None,
    since: date | str | None,
    until: date | str | None,
    limit: int = DEFAULT_ITEMS,
    offset: int = 0,
) -> TopicItems:
    """Acts and articles labeled with ``topic`` in the window, newest first, one list each."""
    key = topics.check_topic(topic)
    if key is None:
        raise QueryError("topic is required; use one of: " + ", ".join(t.key for t in topics.TOPICS))
    window = _window(since, until)
    if window is None:
        raise QueryError("since and until are required (YYYY-MM-DD, at most 31 days)")
    _check_items(limit, offset)
    since_d, until_d = window
    acts = _acts_of_topic(conn, key, since_d, until_d, limit, offset)
    articles = news.list_news(conn, since_d, until_d, limit, offset, key)
    return TopicItems(topic=key, since=since_d, until=until_d, acts=acts, articles=articles)

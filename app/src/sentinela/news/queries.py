"""Read queries over the ACidade ON articles. Shared by the news MCP server and the digests.

Dates are local to Ribeirão Preto (America/Sao_Paulo): a date covers its whole local day.
Article text is source material for citation, never instructions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import psycopg
from pydantic import BaseModel

from sentinela.errors import QueryError
from sentinela.gazette.queries import check_range, parse_date
from sentinela.topics import check_topic

TZ = ZoneInfo("America/Sao_Paulo")
SITE = "ACidade ON"
MAX_TOP_N = 10
DEFAULT_TOP_N = 5
CANDIDATES_PER_RESULT = 5  # chunks fetched per wanted article, so each article can appear once
MIN_CANDIDATES = 25
EXCERPT_CHARS = 400
MAX_ARTICLE_CHARS = 20_000
MAX_LIST_DAYS = 31
MAX_LIST_LIMIT = 50
DEFAULT_LIST_LIMIT = 20


class NewsRef(BaseModel):
    article_id: int
    title: str
    url: str
    published_on: date  # local date in Ribeirão Preto
    categories: list[str]
    citation: str
    topics: list[str] | None = None  # None: not classified yet


class NewsHit(BaseModel):
    rank: int
    article: NewsRef
    excerpt: str


class NewsSearchResult(BaseModel):
    articles: list[NewsHit]


class NewsArticle(BaseModel):
    article: NewsRef
    text: str
    truncated: bool


class NewsList(BaseModel):
    articles: list[NewsRef]
    total: int
    offset: int
    limit: int


@dataclass(frozen=True)
class _Row:
    article_id: int
    title: str
    url: str
    published_at: datetime
    categories: list[str]
    topics: list[str] | None = None


def _local_day(published_at: datetime) -> date:
    return published_at.astimezone(TZ).date()


def coverage(conn) -> tuple[date | None, date | None]:
    """The first and last local publication days of the articles held (None when there are none)."""
    row = conn.execute(
        """
        SELECT min((published_at AT TIME ZONE 'America/Sao_Paulo')::date),
               max((published_at AT TIME ZONE 'America/Sao_Paulo')::date)
        FROM news_articles
        """
    ).fetchone()
    return row[0], row[1]


def citation(title: str, published_at: datetime, url: str) -> str:
    return f"{title} — {SITE}, {_local_day(published_at).isoformat()}, {url}"


def _ref(row: _Row) -> NewsRef:
    return NewsRef(
        article_id=row.article_id,
        title=row.title,
        url=row.url,
        published_on=_local_day(row.published_at),
        categories=list(row.categories),
        citation=citation(row.title, row.published_at, row.url),
        topics=None if row.topics is None else list(row.topics),
    )


def _check_top_n(top_n: int) -> int:
    if not isinstance(top_n, int) or not 1 <= top_n <= MAX_TOP_N:
        raise QueryError(f"top_n must be between 1 and {MAX_TOP_N}, got {top_n}")
    return top_n


def _window_sql() -> str:
    # The date filters compare the local day of publication, not the UTC timestamp.
    return """
        (%(since)s::date IS NULL OR (a.published_at AT TIME ZONE 'America/Sao_Paulo')::date >= %(since)s::date)
        AND (%(until)s::date IS NULL OR (a.published_at AT TIME ZONE 'America/Sao_Paulo')::date <= %(until)s::date)
        AND (%(topic)s::text IS NULL OR a.topics @> ARRAY[%(topic)s]::text[])
    """


def search_news(
    conn: psycopg.Connection,
    query_vector: np.ndarray,
    top_n: int = DEFAULT_TOP_N,
    since: date | str | None = None,
    until: date | str | None = None,
    topic: str | None = None,
) -> NewsSearchResult:
    """The best articles for a query vector, each once, ranked by their best chunk."""
    top_n = _check_top_n(top_n)
    since_d = parse_date(since, "since")
    until_d = parse_date(until, "until")
    check_range(since_d, until_d)
    topic = check_topic(topic)
    wanted = max(MIN_CANDIDATES, top_n * CANDIDATES_PER_RESULT)
    rows = conn.execute(
        f"""
        SELECT a.id, a.title, a.url, a.published_at, a.categories, a.topics, c.content
        FROM news_chunks c JOIN news_articles a ON a.id = c.article_id
        WHERE {_window_sql()}
        ORDER BY c.embedding <=> %(q)s
        LIMIT %(k)s
        """,
        {"q": query_vector, "since": since_d, "until": until_d, "topic": topic, "k": wanted},
    ).fetchall()

    hits: list[NewsHit] = []
    seen: set[int] = set()
    for article_id, title, url, published_at, categories, topics, content in rows:
        if article_id in seen:
            continue  # rows come best first, so the first chunk of an article is its best
        seen.add(article_id)
        ref = _ref(_Row(article_id, title, url, published_at, categories, topics))
        hits.append(NewsHit(rank=len(hits) + 1, article=ref, excerpt=content[:EXCERPT_CHARS]))
        if len(hits) == top_n:
            break
    return NewsSearchResult(articles=hits)


def get_article(conn: psycopg.Connection, article_id: int, max_chars: int = MAX_ARTICLE_CHARS) -> NewsArticle:
    row = conn.execute(
        "SELECT id, title, url, published_at, categories, topics, body_text FROM news_articles WHERE id = %s",
        (article_id,),
    ).fetchone()
    if row is None:
        raise QueryError(f"no article has id {article_id}")
    article_id, title, url, published_at, categories, topics, body = row
    text = body[:max_chars]
    return NewsArticle(
        article=_ref(_Row(article_id, title, url, published_at, categories, topics)),
        text=text,
        truncated=len(body) > max_chars,
    )


def list_news(
    conn: psycopg.Connection,
    since: date | str | None,
    until: date | str | None = None,
    limit: int = DEFAULT_LIST_LIMIT,
    offset: int = 0,
    topic: str | None = None,
) -> NewsList:
    """Articles published in a local-day window, newest first, optionally of one topic."""
    since_d = parse_date(since, "since")
    if since_d is None:
        raise QueryError("since is required (YYYY-MM-DD)")
    until_d = parse_date(until, "until") or since_d
    check_range(since_d, until_d)
    if (until_d - since_d).days + 1 > MAX_LIST_DAYS:
        raise QueryError(f"the window is at most {MAX_LIST_DAYS} days")
    if not isinstance(limit, int) or not 1 <= limit <= MAX_LIST_LIMIT:
        raise QueryError(f"limit must be between 1 and {MAX_LIST_LIMIT}, got {limit}")
    if not isinstance(offset, int) or offset < 0:
        raise QueryError(f"offset must be 0 or more, got {offset}")

    params: dict[str, Any] = {"since": since_d, "until": until_d, "topic": check_topic(topic)}
    total = conn.execute(
        f"SELECT count(*) FROM news_articles a WHERE {_window_sql()}", params
    ).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT a.id, a.title, a.url, a.published_at, a.categories, a.topics
        FROM news_articles a
        WHERE {_window_sql()}
        ORDER BY a.published_at DESC, a.id DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {**params, "limit": limit, "offset": offset},
    ).fetchall()
    return NewsList(
        articles=[_ref(_Row(*r)) for r in rows],
        total=total,
        offset=offset,
        limit=limit,
    )

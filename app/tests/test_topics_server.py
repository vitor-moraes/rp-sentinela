"""The topics server with a scripted fake connection: windows, counts, items, tool shapes."""

from datetime import UTC, date, datetime

import anyio
import pytest
from mcp import Client

from sentinela.errors import QueryError
from sentinela.mcp_servers import topics as server_module
from sentinela.mcp_servers.topics import Topics, build_server
from sentinela import topics_queries as tq


class Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class Conn:
    """Answers each kind of query the topics layer makes; records every statement."""

    def __init__(self):
        self.sql: list[str] = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "unnest(a.topics) AS t" in sql and "news_articles" not in sql:
            return Result([("health", 2), ("education", 1)])
        if "unnest(a.topics) AS t" in sql:
            return Result([("health", 1)])
        if "(SELECT count(*) FROM acts" in sql:
            return Result([(3, 4)])
        if "count(*) OVER ()" in sql and "FROM acts" in sql:
            return Result([(7, "PORTARIA Nº 1", "portaria", None, "12.518", date(2026, 11, 10), 2, 1)])
        if "SELECT id, topics FROM acts" in sql:
            return Result([(7, ["health"])])
        if "count(*) FROM acts" in sql:
            return Result([(1,)])
        if "count(*) FROM news_articles" in sql:
            return Result([(1,)])
        if "SELECT a.id, a.title, a.url, a.published_at, a.categories, a.topics" in sql:
            return Result([(5, "Água", "https://www.acidadeon.com/ribeiraopreto/5/",
                            datetime(2026, 11, 10, 14, 0, tzinfo=UTC), ["Cotidiano"], ["water-sanitation"])])
        raise AssertionError(f"unexpected statement: {sql[:80]}")


class NoDb:
    def execute(self, sql, params=None):
        raise AssertionError("no database call expected")


def test_topics_without_a_window_make_no_database_call():
    result = tq.list_topics(NoDb())
    assert [t.key for t in result.topics] == ["health", "water-sanitation", "infrastructure-works",
                                              "mobility", "education", "procurement-contracts"]
    assert all(t.acts is None and t.articles is None for t in result.topics)
    assert result.unclassified_acts is None


def test_counts_per_topic_and_unclassified_for_a_window():
    result = tq.list_topics(Conn(), "2026-11-09", "2026-11-13")
    counts = {t.key: (t.acts, t.articles) for t in result.topics}
    assert counts["health"] == (2, 1)
    assert counts["education"] == (1, 0)
    assert counts["mobility"] == (0, 0)
    assert (result.unclassified_acts, result.unclassified_articles) == (3, 4)


def test_a_window_needs_both_dates_and_at_most_31_days():
    with pytest.raises(QueryError, match="needed together"):
        tq.list_topics(NoDb(), "2026-11-09", None)
    with pytest.raises(QueryError, match="at most 31 days"):
        tq.list_topics(NoDb(), "2026-11-01", "2026-12-02")
    with pytest.raises(QueryError, match="since .* must not be after"):
        tq.list_topics(NoDb(), "2026-11-13", "2026-11-09")


def test_topic_items_returns_two_separate_lists_with_citations_and_topics():
    result = tq.topic_items(Conn(), "health", "2026-11-09", "2026-11-13")
    assert result.topic == "health"
    assert [a.act_id for a in result.acts.acts] == [7]
    assert result.acts.acts[0].topics == ["health"]
    assert result.acts.total == 1
    assert [a.article_id for a in result.articles.articles] == [5]
    assert result.articles.articles[0].topics == ["water-sanitation"]
    assert result.articles.total == 1


def test_topic_items_rejects_a_missing_or_unknown_topic_and_bad_paging():
    with pytest.raises(QueryError, match="topic is required"):
        tq.topic_items(NoDb(), None, "2026-11-09", "2026-11-13")
    with pytest.raises(QueryError, match="unknown topic"):
        tq.topic_items(NoDb(), "crime", "2026-11-09", "2026-11-13")
    with pytest.raises(QueryError, match="since and until are required"):
        tq.topic_items(NoDb(), "health", None, None)
    with pytest.raises(QueryError, match="limit must be between 1 and 50"):
        tq.topic_items(NoDb(), "health", "2026-11-09", "2026-11-13", limit=51)


def test_server_lists_its_tools_with_annotations_and_says_labels_are_automatic():
    async def run():
        async with Client(build_server(Topics(connect=Conn))) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in anyio.run(run)}
    assert set(tools) == {"list_topics", "topic_items", "list_digests", "get_digest", "publish_digest", "unpublish_digest"}
    assert tools["topic_items"].input_schema["required"] == ["topic", "since", "until"]
    for name in ("list_topics", "topic_items", "list_digests", "get_digest"):
        assert tools[name].annotations.read_only_hint is True, name
    assert tools["publish_digest"].annotations.read_only_hint is False
    assert tools["publish_digest"].annotations.destructive_hint is False
    assert tools["unpublish_digest"].annotations.read_only_hint is False
    assert tools["unpublish_digest"].annotations.destructive_hint is True
    assert "automatic classifier" in server_module.INSTRUCTIONS
    assert "not what the city did" in server_module.INSTRUCTIONS


def test_result_count_is_acts_plus_articles():
    items = tq.topic_items(Conn(), "health", "2026-11-09", "2026-11-13")
    assert server_module._count(items) == 2

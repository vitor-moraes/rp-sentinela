"""News read queries with a fake connection: dedupe, limits, local-day dates, citations."""

from datetime import UTC, date, datetime

import numpy as np
import pytest

from sentinela.errors import QueryError
from sentinela.news import queries as q

VEC = np.zeros(1024, dtype=np.float32)
URL = "https://www.acidadeon.com/ribeiraopreto/{}/"


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    """Returns the queued results in order, one per execute call."""

    def __init__(self, *results):
        self.results = list(results)
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        return self.results.pop(0)


def row(article_id, published_at=datetime(2026, 12, 10, 14, 0, tzinfo=UTC), body="Corpo"):
    return (article_id, f"Título {article_id}", URL.format(article_id), published_at, ["Cotidiano"], None, body)


def test_an_article_appears_once_even_when_several_chunks_match():
    chunks = [row(1, body="melhor"), row(1, body="segundo"), row(2, body="outro"), row(3, body="x")]
    result = q.search_news(FakeConn(FakeResult(chunks)), VEC, top_n=2)
    assert [h.article.article_id for h in result.articles] == [1, 2]
    assert result.articles[0].excerpt == "melhor"
    assert [h.rank for h in result.articles] == [1, 2]


def test_no_match_is_an_empty_result_not_an_error():
    assert q.search_news(FakeConn(FakeResult([])), VEC).articles == []


def test_excerpt_is_cut_to_400_characters():
    long = row(1, body="a" * 1000)
    hit = q.search_news(FakeConn(FakeResult([long])), VEC, top_n=1).articles[0]
    assert len(hit.excerpt) == 400


@pytest.mark.parametrize("top_n", [0, 11])
def test_top_n_out_of_range_is_refused(top_n):
    with pytest.raises(QueryError, match="top_n must be between 1 and 10"):
        q.search_news(FakeConn(), VEC, top_n=top_n)


def test_since_after_until_is_refused():
    with pytest.raises(QueryError):
        q.search_news(FakeConn(), VEC, since="2026-12-12", until="2026-12-10")


def test_late_night_story_belongs_to_its_local_day():
    # 01:30 UTC on 12 Dec is 22:30 on 11 Dec in Ribeirão Preto (UTC-3).
    late = row(7, published_at=datetime(2026, 12, 12, 1, 30, tzinfo=UTC))
    ref = q.search_news(FakeConn(FakeResult([late])), VEC, top_n=1).articles[0].article
    assert ref.published_on == date(2026, 12, 11)
    assert "— ACidade ON, 2026-12-11, " in ref.citation


def test_citation_has_title_site_date_and_url():
    ref = q.get_article(FakeConn(FakeResult([row(4)])), 4).article
    assert ref.citation == f"Título 4 — ACidade ON, 2026-12-10, {URL.format(4)}"


def test_unknown_article_id_is_a_clear_error():
    with pytest.raises(QueryError, match="no article has id 99"):
        q.get_article(FakeConn(FakeResult([])), 99)


def test_long_article_is_cut_and_flagged():
    art = q.get_article(FakeConn(FakeResult([row(5, body="x" * 50)])), 5, max_chars=20)
    assert art.truncated and len(art.text) == 20


def test_short_article_is_not_flagged():
    art = q.get_article(FakeConn(FakeResult([row(5, body="curto")])), 5)
    assert not art.truncated and art.text == "curto"


def test_list_is_refused_for_a_window_over_31_days():
    with pytest.raises(QueryError, match="at most 31 days"):
        q.list_news(FakeConn(), "2026-10-01", "2026-12-15")


def test_list_is_refused_when_until_is_before_since():
    with pytest.raises(QueryError):
        q.list_news(FakeConn(), "2026-12-10", "2026-12-09")


def test_list_is_refused_for_a_limit_out_of_range():
    with pytest.raises(QueryError, match="limit must be between 1 and 50"):
        q.list_news(FakeConn(), "2026-12-10", limit=51)


def test_list_needs_a_since_date():
    with pytest.raises(QueryError, match="since is required"):
        q.list_news(FakeConn(), None)


def test_list_returns_total_and_page_past_the_end_is_empty():
    result = q.list_news(FakeConn(FakeResult([(3,)]), FakeResult([])), "2026-12-10", offset=500)
    assert result.articles == [] and result.total == 3 and result.offset == 500


def test_list_orders_newest_first_in_sql():
    conn = FakeConn(FakeResult([(1,)]), FakeResult([row(1)[:5] + (None,)]))
    q.list_news(conn, "2026-12-10")
    assert "ORDER BY a.published_at DESC" in conn.sql[1][0]


def test_topic_filter_and_topics_on_references():
    labeled = row(1)[:5] + (["health"],) + ("texto",)
    conn = FakeConn(FakeResult([labeled]))
    result = q.search_news(conn, VEC, top_n=1, topic="health")
    sql, params = conn.sql[-1]
    assert params["topic"] == "health" and "a.topics @> ARRAY[%(topic)s]::text[]" in sql
    assert result.articles[0].article.topics == ["health"]


def test_unknown_news_topic_is_rejected_before_any_query():
    conn = FakeConn(FakeResult([]))
    with pytest.raises(QueryError, match="unknown topic"):
        q.list_news(conn, "2026-12-10", topic="crime")
    assert conn.sql == []


def test_unclassified_article_has_null_topics():
    ref = q.get_article(FakeConn(FakeResult([row(4)])), 4).article
    assert ref.topics is None

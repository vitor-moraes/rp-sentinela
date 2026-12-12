"""Digest storage: the rules hold before any SQL runs; the SQL itself is checked on the real database, rolled back."""

from datetime import date

import pytest

from sentinela import db
from sentinela.digests import queries as q
from sentinela.errors import QueryError


class NoSql:
    """A connection that fails the test if any statement reaches it."""

    def cursor(self):
        raise AssertionError("a rule should have refused before any SQL ran")


def publish_args(**overrides):
    args = dict(
        run_id="run-1", topic="health", since="2026-12-10", until="2026-12-11",
        title="Water supply", subtitle="Water supply, 10 to 11 December",
        text="Resumo [article 1].", citations=["1"], score=5, failed=[],
    )
    args.update(overrides)
    return args


@pytest.mark.parametrize("overrides, message", [
    ({"topic": "saude"}, "unknown topic"),
    ({"topic": None}, "a topic is required"),
    ({"since": "2026-11-01", "until": "2026-12-11"}, "longer than 31 days"),
    ({"since": "2026-12-11", "until": "2026-12-10"}, "must not be after"),
    ({"text": "   "}, "text is empty"),
    ({"citations": []}, "at least one article"),
    ({"score": 6}, "between 0 and 5"),
])
def test_publish_refuses_bad_input_before_sql(overrides, message):
    with pytest.raises(QueryError, match=message):
        q.publish(NoSql(), **publish_args(**overrides))


def test_unpublish_needs_a_reason():
    with pytest.raises(QueryError, match="reason is required"):
        q.unpublish(NoSql(), 1, "  ")


def test_list_refuses_unknown_status_and_big_limits():
    with pytest.raises(QueryError, match="status must be"):
        q.list_digests(NoSql(), status="deleted")
    with pytest.raises(QueryError, match="limit must be"):
        q.list_digests(NoSql(), limit=51)


class Rollback(Exception):
    pass


def test_publish_list_unpublish_round_trip_on_the_real_database():
    try:
        conn = db.connect()
    except Exception:
        pytest.skip("no database reachable")
    try:
        with conn.transaction():
            digest_id = q.publish(conn, **publish_args())
            published = q.get(conn, digest_id)
            assert published.status == "published" and published.topic == "health"
            assert published.since == date(2026, 12, 10) and published.citations == ["1"]
            assert [d.id for d in q.list_digests(conn, topic="health", since="2026-12-01", until="2026-12-31")] == [digest_id]
            q.unpublish(conn, digest_id, "fonte errada")
            assert q.get(conn, digest_id).status == "unpublished"
            assert digest_id not in [d.id for d in q.list_digests(conn)]
            with pytest.raises(QueryError, match="no published digest"):
                q.unpublish(conn, digest_id, "de novo")
            raise Rollback  # leave the database as it was
    except Rollback:
        pass
    finally:
        conn.close()


def test_run_bookkeeping_is_upserted_and_listed_as_pending_on_the_real_database():
    try:
        conn = db.connect()
    except Exception:
        pytest.skip("no database reachable")
    run_id = "bookkeeping-test"
    try:
        with conn.transaction():
            q.record_run(conn, run_id, "health", "2026-12-10", "2026-12-11", {"status": "running", "articles": 3})
            q.record_run(conn, run_id, "health", "2026-12-10", "2026-12-11", {"status": "awaiting_review", "score": 4, "failed": ["length"]})
            pending = [p for p in q.pending_runs(conn) if p["run_id"] == run_id]
            assert len(pending) == 1 and pending[0]["score"] == 4 and pending[0]["failed"] == ["length"]
            raise Rollback
    except Rollback:
        pass
    finally:
        conn.close()

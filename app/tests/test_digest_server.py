"""The digest tools on the topics server: reads never open a writable connection; each write opens one and closes it."""

from datetime import date

import anyio
import pytest
from mcp import Client

from sentinela.digests import queries as digest_queries
from sentinela.errors import QueryError
from sentinela.mcp_servers import topics as server_module
from sentinela.mcp_servers.topics import Topics, build_server


class Conn:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Writable:
    """Records each writable connection: opened, then committed or rolled back, then closed."""

    def __init__(self):
        self.log = []

    def __call__(self):
        log = self.log
        log.append("open")

        class Session:
            def __enter__(self):
                return Conn()

            def __exit__(self, exc_type, *rest):
                log.append("rollback" if exc_type else "commit")
                log.append("close")
                return False

        return Session()


def opened_by_reads():
    raise AssertionError("a read must not open a writable connection")


def call(writable, tool, args, monkeypatch=None):
    async def run():
        async with Client(build_server(Topics(connect=Conn, writable=writable))) as client:
            return await client.call_tool(tool, args)

    return anyio.run(run)


def digest(**overrides):
    row = dict(
        id=7, run_id="run-1", topic="health", since=date(2026, 12, 10), until=date(2026, 12, 11),
        title="Water supply", subtitle="S", text="Resumo [article 1].", citations=["1"], score=5, failed=[], status="published",
        published_at="2026-12-12T10:00:00+00:00",
    )
    row.update(overrides)
    return digest_queries.Digest(**row)


def test_reads_never_open_a_writable_connection(monkeypatch):
    monkeypatch.setattr(digest_queries, "get", lambda conn, digest_id: digest())
    monkeypatch.setattr(digest_queries, "list_digests", lambda conn, **kw: [digest()])
    result = call(opened_by_reads, "get_digest", {"digest_id": 7})
    assert result.structured_content["id"] == 7 and result.structured_content["score"] == 5
    listed = call(opened_by_reads, "list_digests", {"topic": "health", "since": "2026-12-10", "until": "2026-12-11"})
    assert listed.structured_content["digests"][0]["citations"] == ["1"]


def test_publish_opens_one_writable_connection_and_commits(monkeypatch):
    seen = {}

    def publish(conn, **kwargs):
        seen.update(kwargs)
        return 7

    monkeypatch.setattr(digest_queries, "publish", publish)
    writable = Writable()
    result = call(writable, "publish_digest", {
        "run_id": "run-1", "topic": "health", "since": "2026-12-10", "until": "2026-12-11",
        "title": "Water supply", "subtitle": "Water supply, 10 to 11 December",
        "text": "Resumo [article 1].", "citations": ["1"], "score": 5, "failed": [],
    })
    assert result.structured_content == {"id": 7, "status": "published"}
    assert writable.log == ["open", "commit", "close"]
    assert seen["citations"] == ["1"]


def test_a_refused_publish_rolls_back_and_closes(monkeypatch):
    def publish(conn, **kwargs):
        raise QueryError("run run-1 is not awaiting publication")

    monkeypatch.setattr(digest_queries, "publish", publish)
    writable = Writable()
    result = call(writable, "publish_digest", {
        "run_id": "run-1", "topic": "health", "since": "2026-12-10", "until": "2026-12-11",
        "title": "T", "subtitle": "S",
        "text": "x [article 1].", "citations": ["1"], "score": 5, "failed": [],
    })
    assert result.is_error and "not awaiting publication" in result.content[0].text
    assert writable.log == ["open", "rollback", "close"]


def test_an_unknown_topic_is_refused_before_the_database_is_opened():
    writable = Writable()
    result = call(writable, "publish_digest", {
        "run_id": "run-1", "topic": "saude", "since": "2026-12-10", "until": "2026-12-11",
        "title": "T", "subtitle": "S",
        "text": "x [article 1].", "citations": ["1"], "score": 5, "failed": [],
    })
    assert result.is_error and "health" in result.content[0].text
    assert writable.log == []


def test_unpublish_is_a_destructive_write_with_a_reason(monkeypatch):
    calls = []
    monkeypatch.setattr(digest_queries, "unpublish", lambda conn, digest_id, reason: calls.append((digest_id, reason)))
    writable = Writable()
    result = call(writable, "unpublish_digest", {"digest_id": 7, "reason": "fonte errada"})
    assert result.structured_content == {"id": 7, "status": "unpublished"}
    assert calls == [(7, "fonte errada")] and writable.log == ["open", "commit", "close"]


def test_digest_instructions_say_writes_need_approval():
    assert "reviewer approves" in server_module.INSTRUCTIONS

"""The runner's gateway calls, with a fake gateway: gathering skips unreadable articles and publishing carries an approval."""

from types import SimpleNamespace

import anyio
import pytest

from sentinela.digests import runner


class FakeGateway:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []
        self.approvals = []

    def call(self, name, args=None, approval=None):
        self.calls.append((name, dict(args or {}), approval))

        async def reply():
            return self.replies[name](args or {})

        return reply()

    def issue_approval(self, name, args):
        self.approvals.append((name, dict(args)))
        return "token-1"


def ok(result):
    return SimpleNamespace(status="ok", result=result, message=None)


def failed(message):
    return SimpleNamespace(status="error", result=None, message=message)


def listing(ids):
    return {"articles": {"articles": [{"article_id": i} for i in ids], "total": len(ids), "offset": 0, "limit": 15}, "acts": {}}


def article(args):
    i = args["article_id"]
    return {"article": {"article_id": i, "title": f"t{i}", "url": f"u{i}"}, "text": f"corpo {i}", "truncated": False}


def test_gathering_maps_articles_and_skips_one_that_cannot_be_read():
    gw = FakeGateway({
        "topics.topic_items": lambda args: ok(listing([1, 2, 3])),
        "news.get_article": lambda args: failed("no such article") if args["article_id"] == 2 else ok(article(args)),
    })
    articles = anyio.run(runner._gather, gw, "health", "2026-12-10", "2026-12-11")
    assert [a["id"] for a in articles] == [1, 3]
    assert articles[0] == {"id": 1, "title": "t1", "url": "u1", "text": "corpo 1"}
    assert gw.calls[0] == ("topics.topic_items", {"topic": "health", "since": "2026-12-10", "until": "2026-12-11", "limit": 15}, None)


def test_a_failed_listing_stops_the_run_with_its_message():
    gw = FakeGateway({"topics.topic_items": lambda args: failed("unknown topic 'saude'")})
    with pytest.raises(runner.DigestError, match="unknown topic"):
        anyio.run(runner._gather, gw, "saude", "2026-12-10", "2026-12-11")


def test_publishing_issues_an_approval_for_the_exact_digest_and_passes_it():
    digest = {"run_id": "r1", "topic": "health", "since": "2026-12-10", "until": "2026-12-11",
              "text": "x [notícia 1].", "citations": ["1"], "score": 5, "failed": []}
    gw = FakeGateway({"topics.publish_digest": lambda args: ok({"id": 42, "status": "published"})})
    digest_id = anyio.run(runner._publish, gw, digest)
    assert digest_id == 42
    assert gw.approvals == [("topics.publish_digest", digest)]
    assert gw.calls == [("topics.publish_digest", digest, "token-1")]


def test_a_refused_publish_raises():
    gw = FakeGateway({"topics.publish_digest": lambda args: failed("needs an approval")})
    with pytest.raises(runner.DigestError, match="needs an approval"):
        anyio.run(runner._publish, gw, {"run_id": "r1"})

"""Reranking in retrieval and the OpenRouter rerank client, with fakes: no API calls."""

import logging
from datetime import date

import pytest

from sentinela.rag import rerank, retrieval
from sentinela.rag.retrieval import Hit, rerank_hits, retrieve


def hit(chunk_id, act_id, seq=0, content=None):
    return Hit(
        chunk_id, 0.1, act_id, seq, "edital", f"ATO {act_id}", None, date(2026, 11, 10), "12.518", 1,
        content or f"ATO {act_id} chunk {seq}",
    )  # fmt: skip


class FakeConn:
    """Answers group_by_act's query: act_id -> (content, n_chunks)."""

    def __init__(self, acts):
        self.acts = acts

    def execute(self, sql, params):
        rows = [(i, *self.acts[i]) for i in params[0]]
        return type("Result", (), {"fetchall": lambda self: rows})()


class FakeReranker:
    model = "fake"

    def __init__(self, scores_by_act):
        self.scores_by_act = scores_by_act
        self.calls = 0

    def score(self, question, texts):
        self.calls += 1
        return [self.scores_by_act[int(t.split()[1])] for t in texts]


class FailingReranker:
    model = "broken"

    def score(self, question, texts):
        raise RuntimeError("model crashed")


# Five acts found by search, in this order; act 50 holds the answer.
SEARCH = [hit(1, 10), hit(2, 20), hit(3, 30), hit(4, 40), hit(5, 50)]
ACTS = {i: (f"small act {i}", 1) for i in (10, 20, 30, 40, 50)}


@pytest.fixture
def searched(monkeypatch):
    """retrieve's search returns SEARCH and records how many chunks were asked for."""
    asked = {}

    def fake_search(conn, embeddings, question, k, **kwargs):
        asked["k"] = k
        return list(SEARCH)

    monkeypatch.setattr(retrieval, "search", fake_search)
    return asked


def test_rerank_hits_sorts_by_score_and_stores_it():
    ranked = rerank_hits(FakeReranker({10: 0.1, 20: 0.2, 30: 0.3, 40: 0.4, 50: 0.9}), "q", SEARCH)
    assert [h.act_id for h in ranked] == [50, 40, 30, 20, 10]
    assert ranked[0].score == 0.9


def test_chunks_without_the_title_get_it_back_for_scoring():
    seen = []

    class Recorder:
        model = "rec"

        def score(self, question, texts):
            seen.extend(texts)
            return [0.0] * len(texts)

    rerank_hits(Recorder(), "q", [hit(1, 10, content="ATO 10 opening"), hit(2, 10, 1, content="later text")])
    assert seen == ["ATO 10 opening", "ATO 10\nlater text"]


def test_fifth_place_act_moves_to_the_top_and_list_is_cut(searched):
    reranker = FakeReranker({10: 0.1, 20: 0.2, 30: 0.3, 40: 0.4, 50: 0.9})
    sources = retrieve(FakeConn(ACTS), None, "q", rerank=True, top_n=3, reranker=reranker)
    assert [s.act_id for s in sources] == [50, 40, 30]
    assert searched["k"] == 30  # rerank_candidates, not k


def test_fewer_acts_than_top_n_are_all_kept(monkeypatch):
    monkeypatch.setattr(retrieval, "search", lambda *a, **kw: [hit(1, 10), hit(2, 20)])
    sources = retrieve(FakeConn(ACTS), None, "q", rerank=True, top_n=3, reranker=FakeReranker({10: 0.5, 20: 0.6}))
    assert [s.act_id for s in sources] == [20, 10]


def test_no_candidates_means_no_scorer_call(monkeypatch):
    monkeypatch.setattr(retrieval, "search", lambda *a, **kw: [])
    reranker = FakeReranker({})
    assert retrieve(FakeConn({}), None, "q", rerank=True, top_n=3, reranker=reranker) == []
    assert reranker.calls == 0


def test_reranking_off_keeps_search_order_and_all_acts(searched):
    sources = retrieve(FakeConn(ACTS), None, "q", k=8, rerank=False)
    assert [s.act_id for s in sources] == [10, 20, 30, 40, 50]
    assert searched["k"] == 8


def test_failing_reranker_falls_back_to_search_order_cut_to_top_n(searched, caplog):
    with caplog.at_level(logging.WARNING):
        sources = retrieve(FakeConn(ACTS), None, "q", rerank=True, top_n=2, reranker=FailingReranker())
    assert [s.act_id for s in sources] == [10, 20]
    assert "reranking failed" in caplog.text


def test_unloadable_model_falls_back(searched, monkeypatch, caplog):
    def boom(model):
        raise OSError("no network")

    monkeypatch.setattr(rerank, "_load", boom)
    with caplog.at_level(logging.WARNING):
        sources = retrieve(FakeConn(ACTS), None, "q", rerank=True, top_n=2)
    assert [s.act_id for s in sources] == [10, 20]
    assert "could not be set up" in caplog.text


def test_get_reranker_returns_none_when_loading_fails(monkeypatch):
    def boom(model):
        raise OSError("no network")

    monkeypatch.setattr(rerank, "_load", boom)
    assert rerank.get_reranker("any/model") is None


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, body):
        self.body = body
        self.sent = None

    def post(self, url, headers, timeout, json):
        self.sent = {"url": url, "json": json}
        return FakeResponse(self.body)


def test_openrouter_scores_follow_the_input_order():
    body = {
        "model": "rerank-5-fast",
        "results": [{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.2}],
        "usage": {"cost": 0.0002},
    }
    session = FakeSession(body)
    reranker = rerank.OpenRouterReranker("cohere/rerank-5-fast", "key", "https://openrouter.ai/api/v1/", session)

    assert reranker.score("q", ["a", "b"]) == [0.2, 0.9]
    assert session.sent["url"] == "https://openrouter.ai/api/v1/rerank"
    assert session.sent["json"] == {"model": "cohere/rerank-5-fast", "query": "q", "documents": ["a", "b"]}


def test_openrouter_missing_scores_raise_so_retrieval_falls_back():
    session = FakeSession({"results": [{"index": 0, "relevance_score": 0.5}]})
    reranker = rerank.OpenRouterReranker("m", "key", "https://x/api/v1", session)
    with pytest.raises(ValueError, match="1 scores for 2 texts"):
        reranker.score("q", ["a", "b"])


def test_openrouter_is_not_called_without_texts():
    session = FakeSession({})
    assert rerank.OpenRouterReranker("m", "key", "https://x", session).score("q", []) == []
    assert session.sent is None


def test_no_api_key_means_no_reranker(monkeypatch):
    from sentinela.config import get_settings

    settings = get_settings().model_copy(update={"openrouter_api_key": None})
    monkeypatch.setattr(rerank, "get_settings", lambda: settings)
    assert rerank.get_reranker("cohere/rerank-5-fast") is None

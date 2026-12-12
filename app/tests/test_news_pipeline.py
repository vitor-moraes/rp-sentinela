"""News ingestion with a fake database and fake embeddings: skip, store, isolate failures."""

from contextlib import contextmanager
from datetime import UTC, datetime

import numpy as np
import pytest

from sentinela import db
from sentinela.ingestion import news_pipeline
from sentinela.ingestion.news import FeedError, NewsItem


class FakeEmbeddings:
    model = "fake-embed"

    def __init__(self) -> None:
        self.calls = 0

    def embed_array(self, texts):
        self.calls += 1
        return np.zeros((len(texts), 1024), dtype=np.float32)


class FakeConn:
    @contextmanager
    def transaction(self):
        yield


def item(guid: str, body: str, title: str = "Título") -> NewsItem:
    return NewsItem(
        guid=guid,
        url=f"https://www.acidadeon.com/ribeiraopreto/{guid}/",
        title=title,
        published_at=datetime(2026, 12, 12, 14, 0, tzinfo=UTC),
        categories=("Cotidiano",),
        body_html=body,
    )


@pytest.fixture
def stored(monkeypatch):
    rows: dict[str, list] = {"articles": [], "chunks": []}
    monkeypatch.setattr(db, "known_news_guids", lambda conn: {"known-1"})

    def insert_article(conn, **kwargs):
        if kwargs["title"] == "quebra":
            raise RuntimeError("database write failed")
        rows["articles"].append(kwargs)
        return len(rows["articles"])

    def insert_chunks(conn, article_id, contents, vectors, model):
        rows["chunks"].append((article_id, list(contents), model))

    monkeypatch.setattr(db, "insert_news_article", insert_article)
    monkeypatch.setattr(db, "insert_news_chunks", insert_chunks)
    return rows


def test_known_articles_are_skipped_before_any_model_call(stored):
    embeddings = FakeEmbeddings()
    stats = news_pipeline.ingest_items(FakeConn(), [item("known-1", "<p>Texto</p>")], embeddings)
    assert (stats.stored, stats.skipped, stats.failed) == (0, 1, [])
    assert embeddings.calls == 0
    assert stored["articles"] == []


def test_new_article_is_stored_with_clean_text_and_chunks(stored):
    embeddings = FakeEmbeddings()
    body = "<p>Moradores relatam falta de água.</p><script>x()</script><p>CPF 123.456.789-09</p>"
    stats = news_pipeline.ingest_items(FakeConn(), [item("new-1", body)], embeddings)
    assert stats.stored == 1
    article = stored["articles"][0]
    assert article["guid"] == "new-1"
    assert article["url"].endswith("/new-1/")
    assert article["categories"] == ("Cotidiano",)
    assert "<" not in article["body_text"] and "x()" not in article["body_text"]
    assert "123.456.789" not in article["body_text"]
    assert "[CPF]" in article["body_text"]
    article_id, chunks, model = stored["chunks"][0]
    assert article_id == 1 and model == "fake-embed" and chunks


def test_one_bad_item_does_not_stop_the_run(stored):
    items = [
        item("empty-1", "<script>only script</script>"),
        item("quebra-1", "<p>Texto</p>", title="quebra"),
        item("new-2", "<p>Texto que entra</p>"),
    ]
    stats = news_pipeline.ingest_items(FakeConn(), items, FakeEmbeddings())
    assert stats.stored == 1
    assert [g for g, _ in stats.failed] == ["empty-1", "quebra-1"]
    assert "no text" in stats.failed[0][1]
    assert "database write failed" in stats.failed[1][1]
    assert [a["guid"] for a in stored["articles"]] == ["new-2"]


def test_feed_failure_stores_nothing_and_returns_error(monkeypatch):
    def boom(url=None, **kwargs):
        raise FeedError("feed returned HTTP 503")

    touched = []
    monkeypatch.setattr(news_pipeline, "fetch_feed", boom)
    monkeypatch.setattr(news_pipeline.db, "connect", lambda *a, **k: touched.append(1))
    assert news_pipeline.run(url="https://feed.example/rss") == 1
    assert touched == []


def test_reclean_changes_only_articles_whose_text_changes(monkeypatch):
    stored = {
        1: "Texto da matéria.\nFoto: Divulgação",
        2: "Texto limpo, sem rodapé.",
    }
    monkeypatch.setattr(db, "news_bodies", lambda conn: sorted(stored.items()))
    written = []

    def replace(conn, article_id, body_text, contents, vectors, model):
        written.append((article_id, body_text, len(contents)))

    monkeypatch.setattr(db, "replace_news_text", replace)
    embeddings = FakeEmbeddings()
    changed = news_pipeline.reclean(FakeConn(), embeddings)
    assert changed == 1
    assert written == [(1, "Texto da matéria.", 1)]
    assert embeddings.calls == 1  # only the changed article was embedded

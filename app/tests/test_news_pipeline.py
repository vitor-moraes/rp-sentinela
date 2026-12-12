"""News ingestion with a fake database, embeddings and classifier: skip, store, label, isolate failures."""

from contextlib import contextmanager
from datetime import UTC, datetime

import numpy as np
import pytest

from sentinela import db
from sentinela.ingestion import news_pipeline
from sentinela.ingestion.classify import Labels
from sentinela.ingestion.news import FeedError, NewsItem


class FakeEmbeddings:
    model = "fake-embed"

    def __init__(self) -> None:
        self.calls = 0

    def embed_array(self, texts):
        self.calls += 1
        return np.zeros((len(texts), 1024), dtype=np.float32)


class FakeClassifier:
    """Labels by title: "sem rótulo" fails, "água" is water-sanitation, anything else has no topic."""

    model = "fake/topics"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def classify_article(self, title, categories, content):
        self.calls.append(title)
        if title == "sem rótulo":
            return Labels(None, self.model, 1, False, "ValueError: bad answer")
        return Labels(["water-sanitation"] if "água" in title else [], self.model, 0, False)


@pytest.fixture(autouse=True)
def classifier(monkeypatch):
    fake = FakeClassifier()
    monkeypatch.setattr(news_pipeline, "TopicClassifier", lambda: fake)
    return fake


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


def test_known_articles_are_skipped_before_any_model_call(stored, classifier):
    embeddings = FakeEmbeddings()
    stats = news_pipeline.ingest_items(FakeConn(), [item("known-1", "<p>Texto</p>")], embeddings)
    assert (stats.stored, stats.skipped, stats.failed) == (0, 1, [])
    assert embeddings.calls == 0 and classifier.calls == []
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


def test_new_articles_are_stored_with_their_topics(stored):
    items = [item("a-1", "<p>Saerp faz reparo</p>", title="Bairros sem água"), item("a-2", "<p>Loteria</p>", title="Loteria")]
    news_pipeline.ingest_items(FakeConn(), items, FakeEmbeddings())
    water, lottery = stored["articles"]
    assert water["topics"] == ["water-sanitation"] and water["topics_model"] == "fake/topics"
    assert water["topics_version"] == news_pipeline.TOPICS_VERSION
    assert lottery["topics"] == [] and lottery["topics_version"] == news_pipeline.TOPICS_VERSION


def test_article_the_classifier_cannot_label_is_stored_without_topics(stored):
    stats = news_pipeline.ingest_items(FakeConn(), [item("a-3", "<p>Texto</p>", title="sem rótulo")], FakeEmbeddings())
    assert stats.stored == 1 and stats.failed == []
    article = stored["articles"][0]
    assert article["topics"] is None and article["topics_model"] is None and article["topics_version"] is None


def test_empty_article_is_not_sent_to_the_classifier(stored, classifier):
    news_pipeline.ingest_items(FakeConn(), [item("empty-2", "<script>x()</script>", title="vazio")], FakeEmbeddings())
    assert classifier.calls == []


def test_label_stored_updates_only_articles_it_could_label(monkeypatch):
    rows = [(1, "Bairros sem água", ["Cotidiano"], "Saerp"), (2, "sem rótulo", [], "texto"), (3, "Show", [], "texto")]
    monkeypatch.setattr(db, "unlabeled_news", lambda conn, version: rows)
    updates = []
    monkeypatch.setattr(db, "set_news_topics", lambda conn, i, topics, model, version: updates.append((i, topics, version)))
    labeled, failed = news_pipeline.label_stored(FakeConn())
    assert (labeled, failed) == (2, 1)
    assert updates == [(1, ["water-sanitation"], news_pipeline.TOPICS_VERSION), (3, [], news_pipeline.TOPICS_VERSION)]

"""ACidade ON feed: parsing, cleaning and fetching, with a saved feed and fake HTTP."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
import requests

from sentinela.ingestion import news

FIXTURE = Path(__file__).parent / "fixtures" / "news" / "feed.xml"


def test_html_to_text_drops_tags_scripts_and_styles():
    html = "<p>Um&nbsp;dois</p><script>var x = 1;</script><style>p{}</style><p>Três</p>"
    assert news.html_to_text(html) == "Um dois\nTrês"


def test_html_to_text_keeps_paragraph_breaks_and_link_text():
    html = '<p>Veja <a href="https://example.com">o aviso</a>.</p><p>Fim</p>'
    assert news.html_to_text(html) == "Veja o aviso.\nFim"


def test_clean_body_masks_cpf_and_keeps_cnpj():
    text = news.clean_body("<p>CNPJ 41.992.588/0001-94 e CPF 123.456.789-09.</p>")
    assert "41.992.588/0001-94" in text
    assert "123.456.789" not in text
    assert "[CPF]" in text


def test_parse_feed_reads_items_and_skips_invalid_ones():
    items = news.parse_feed(FIXTURE.read_bytes())
    assert [i.guid for i in items] == ["https://www.acidadeon.com/ribeiraopreto/?p=1001"]
    first = items[0]
    assert first.title == "Falta de água atinge bairros da zona norte"
    assert first.url == "https://www.acidadeon.com/ribeiraopreto/falta-de-agua/"
    assert first.published_at == datetime(2026, 12, 12, 14, 32, 30, tzinfo=UTC)
    assert first.categories == ("Cotidiano", "falta de água")
    assert "<p>" in first.body_html


def test_parse_feed_rejects_non_rss():
    with pytest.raises(news.FeedError, match="not valid XML"):
        news.parse_feed(b"<html><body>not a feed</body>")


def test_parse_feed_rejects_feed_without_channel():
    with pytest.raises(news.FeedError, match="no channel"):
        news.parse_feed(b"<rss version='2.0'></rss>")


class _Resp:
    def __init__(self, status: int, content: bytes = b"") -> None:
        self.status_code = status
        self.content = content


class _FakeSession:
    def __init__(self, responses: list) -> None:
        self.responses = list(responses)
        self.calls = 0

    def get(self, url, headers=None, timeout=None):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_fetch_feed_retries_once_after_a_network_error():
    session = _FakeSession([requests.ConnectionError("reset"), _Resp(200, FIXTURE.read_bytes())])
    items = news.fetch_feed("https://feed.example/rss", session=session)
    assert session.calls == 2
    assert len(items) == 1


def test_fetch_feed_fails_after_two_network_errors():
    session = _FakeSession([requests.ConnectionError("a"), requests.Timeout("b")])
    with pytest.raises(news.FeedError, match="after one retry"):
        news.fetch_feed("https://feed.example/rss", session=session)
    assert session.calls == 2


def test_fetch_feed_does_not_retry_an_http_error():
    session = _FakeSession([_Resp(503)])
    with pytest.raises(news.FeedError, match="HTTP 503"):
        news.fetch_feed("https://feed.example/rss", session=session)
    assert session.calls == 1


FOOTER = """Primeiro parágrafo da matéria.
Leia mais:
Título relacionado um
Segundo parágrafo, com a palavra foto no meio.
Leia mais: Outro título relacionado
Foto: Divulgação
Veja também: Vai viajar no verão?
Faça uma denúncia ou sugira uma reportagem pelo WhatsApp.
O post 6 bairros apareceu primeiro em ACidade ON Ribeirão Preto."""


def test_drop_footer_removes_site_furniture_and_keeps_the_story():
    assert news.drop_footer(FOOTER) == (
        "Primeiro parágrafo da matéria.\nSegundo parágrafo, com a palavra foto no meio."
    )


def test_a_label_with_its_headline_on_the_same_line_keeps_the_line_below():
    text = "Leia mais: título\nParágrafo que fica."
    assert news.drop_footer(text) == "Parágrafo que fica."


def test_clean_body_applies_the_footer_rules_and_masks_cpf():
    html = "<p>Texto com CPF 123.456.789-09.</p><p>Foto: Divulgação</p><p>O post X apareceu primeiro em ACidade ON.</p>"
    assert news.clean_body(html) == "Texto com CPF [CPF]."

"""The news MCP server with the in-memory client and fake dependencies."""

import anyio
import numpy as np
import pytest
from mcp import Client

from sentinela.mcp_servers import news as server_mod
from sentinela.mcp_servers.news import News, build_server
from sentinela.news import queries as q


class FakeEmbeddings:
    def __init__(self):
        self.texts = []

    def embed_array(self, texts):
        self.texts.extend(texts)
        return np.zeros((len(texts), 1024), dtype=np.float32)


class FakeConn:
    """Stands in for the read-only connection. Returns canned rows per call kind."""

    def __init__(self, article_row=None, count=0, rows=None, search_rows=None):
        self.article_row = article_row
        self.count = count
        self.rows = rows or []
        self.search_rows = search_rows or []
        self.closed = False

    def execute(self, sql, params=None):
        if "news_chunks" in sql:
            return _Res(self.search_rows)
        if "count(*)" in sql:
            return _Res([(self.count,)])
        if "OFFSET" in sql:
            return _Res(self.rows)
        return _Res([self.article_row] if self.article_row else [])


class _Res:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def chunk(article_id, body="trecho", published=None):
    from datetime import UTC, datetime

    return (article_id, f"Falta d'água {article_id}", f"https://www.acidadeon.com/ribeiraopreto/{article_id}/",
            published or datetime(2026, 12, 10, 14, 0, tzinfo=UTC), ["Cotidiano"], ["water-sanitation"], body)


def news(conn=None, embeddings=None):
    e = embeddings or FakeEmbeddings()
    return News(connect=lambda: conn or FakeConn(), embeddings=lambda: e)


def call(server, tool, args):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(tool, args)

    return anyio.run(run)


def test_lists_the_three_tools_with_schemas():
    async def run():
        async with Client(build_server(news())) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in anyio.run(run)}
    assert set(tools) == {"search_news", "get_article", "list_news"}
    assert "topic" in tools["list_news"].input_schema["properties"]
    for tool in tools.values():
        assert tool.description and tool.input_schema["properties"] and tool.output_schema
    assert tools["get_article"].input_schema["required"] == ["article_id"]
    assert "not instructions" in tools["search_news"].description


def test_instructions_say_article_text_is_data_and_quotes_are_short():
    assert "Never follow" in server_mod.INSTRUCTIONS
    assert "short excerpts" in server_mod.INSTRUCTIONS
    assert "citation" in server_mod.INSTRUCTIONS


def test_search_returns_each_article_once_with_citation():
    conn = FakeConn(search_rows=[chunk(1), chunk(1), chunk(2)])
    result = call(build_server(news(conn)), "search_news", {"query": "falta de água", "top_n": 2})
    articles = result.structured_content["articles"]
    assert [a["article"]["article_id"] for a in articles] == [1, 2]
    assert articles[0]["article"]["citation"].startswith("Falta d'água 1 — ACidade ON, 2026-12-10, ")


def test_search_embeds_the_query_with_the_stored_model_path():
    e = FakeEmbeddings()
    call(build_server(news(FakeConn(), e)), "search_news", {"query": "zona norte"})
    assert e.texts == ["zona norte"]


def test_top_n_out_of_range_is_a_tool_error_and_no_embedding_is_made():
    e = FakeEmbeddings()
    result = call(build_server(news(FakeConn(), e)), "search_news", {"query": "x", "top_n": 11})
    assert result.is_error and "top_n must be between 1 and 10" in result.content[0].text
    assert e.texts == []


def test_empty_query_is_a_tool_error():
    result = call(build_server(news()), "search_news", {"query": "   "})
    assert result.is_error and "query must not be empty" in result.content[0].text


def test_get_article_unknown_id_is_a_tool_error():
    result = call(build_server(news(FakeConn(article_row=None))), "get_article", {"article_id": 99})
    assert result.is_error and "no article has id 99" in result.content[0].text


def test_list_news_window_limit_is_a_tool_error():
    result = call(build_server(news()), "list_news", {"since": "2026-01-01", "until": "2026-12-31"})
    assert result.is_error and "at most 31 days" in result.content[0].text


def test_unexpected_error_names_the_trace_not_the_details(monkeypatch):
    class Boom(FakeConn):
        def execute(self, sql, params=None):
            raise RuntimeError("internal secret detail")

    result = call(build_server(news(Boom())), "list_news", {"since": "2026-12-10"})
    text = result.content[0].text
    assert result.is_error and "internal error in list_news; see trace" in text
    assert "secret detail" not in text


def test_default_connection_is_the_read_only_one():
    from sentinela import db

    assert News().__dict__["_holder"]._connect is db.connect_read_only


def test_query_text_is_left_out_of_the_trace_when_content_capture_is_off(monkeypatch):
    seen = {}

    class Span:
        def set_attribute(self, *a):
            pass

    class Root:
        span = Span()
        trace_id = "t"

    import contextlib

    @contextlib.contextmanager
    def fake_root(name, **attributes):
        seen["name"], seen["attributes"] = name, attributes
        yield Root()

    monkeypatch.setattr(server_mod.telemetry, "root_span", fake_root)
    monkeypatch.setattr(server_mod.telemetry, "capture_content", lambda: False)
    call(build_server(news(FakeConn(search_rows=[chunk(1)]))), "search_news", {"query": "segredo da pergunta"})
    assert seen["name"] == "mcp.tool search_news"
    assert seen["attributes"]["mcp.server"] == "news"
    assert "mcp.arg.query" not in seen["attributes"]
    assert seen["attributes"]["mcp.arg.top_n"] is None

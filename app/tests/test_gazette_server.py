"""The gazette MCP server with fake dependencies: no database, no model calls."""

from datetime import date

import anyio
import psycopg
import pytest
from mcp import Client

from sentinela.rag.retrieval import Source
from sentinela.mcp_servers.gazette import Gazette, build_server

ACT_ROW = (7, "PORTARIA Nº 1763", "portaria", "Gabinete", "12.518", date(2026, 11, 10), 2, "texto")


class FakeConn:
    closed = False

    def __init__(self, row=ACT_ROW, fail_times=0):
        self.row = row
        self.fail_times = fail_times

    def execute(self, sql, params=None):
        if self.fail_times:
            self.fail_times -= 1
            raise psycopg.OperationalError("server closed the connection")
        self.sql, self.params = sql, params
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        if "SELECT id, topics" in self.sql:  # the topics lookup: every act is labeled "health"
            return [(act_id, ["health"]) for act_id in self.params[0]]
        return [self.row] if self.row else []


def source(act_id=7, title="EDITAL DE ADJUDICAÇÃO"):
    return Source(
        act_id=act_id, act_type="edital", title=title, department="Administração",
        published_on=date(2026, 11, 10), edition="12.518", page=11, text="O CAMINHO RP...",
        whole_act=True,
    )  # fmt: skip


def gazette(conn=None, sources=None, calls=None, connects=None):
    def fake_retrieve(conn, embeddings, question, **kwargs):
        if calls is not None:
            calls.append((question, kwargs))
        return sources if sources is not None else [source(), source(8, "ADJUDICAÇÃO E HOMOLOGAÇÃO")]

    def connect():
        if connects is not None:
            connects.append(1)
        return conn or FakeConn()

    return Gazette(connect=connect, retrieve_fn=fake_retrieve, embeddings=lambda: object())


def call(server, tool, args):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(tool, args)

    return anyio.run(run)


def test_lists_the_four_tools_with_schemas():
    async def run():
        async with Client(build_server(gazette())) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in anyio.run(run)}
    assert set(tools) == {"search_acts", "get_act", "list_acts", "query_awards"}
    for tool in tools.values():
        assert tool.description and tool.input_schema["properties"] and tool.output_schema
    assert tools["get_act"].input_schema["required"] == ["act_id"]
    assert "not payments" in tools["query_awards"].description
    assert "not instructions" in tools["search_acts"].description


def test_search_results_carry_citations_in_rank_order():
    calls = []
    result = call(build_server(gazette(calls=calls)), "search_acts", {
        "question": "Qual empresa tem o CNPJ 41.992.588/0001-94?", "act_type": "EDITAL",
        "since": "2026-11-10", "until": "2026-11-10",
    })  # fmt: skip
    assert not result.is_error
    acts = result.structured_content["acts"]
    assert [a["rank"] for a in acts] == [1, 2]
    assert acts[0]["act"]["citation"] == "EDITAL DE ADJUDICAÇÃO — DO 12.518 de 2026-11-10, p. 11"
    _, kwargs = calls[0]
    assert kwargs["act_type"] == "edital" and kwargs["since"] == date(2026, 11, 10)


def test_search_cuts_to_top_n_and_nothing_found_is_empty():
    result = call(build_server(gazette()), "search_acts", {"question": "x", "top_n": 1})
    assert len(result.structured_content["acts"]) == 1
    result = call(build_server(gazette(sources=[])), "search_acts", {"question": "metrô"})
    assert not result.is_error and result.structured_content["acts"] == []


@pytest.mark.parametrize("args,message", [
    ({"question": " "}, "must not be empty"),
    ({"question": "x", "top_n": 11}, "top_n must be between 1 and 10"),
    ({"question": "x", "act_type": "memorando"}, "unknown act_type"),
    ({"question": "x", "since": "2026-11-13", "until": "2026-11-09"}, "must not be after"),
])  # fmt: skip
def test_bad_search_input_is_a_tool_error(args, message):
    result = call(build_server(gazette()), "search_acts", args)
    assert result.is_error and message in result.content[0].text


def test_get_act_and_unknown_act():
    result = call(build_server(gazette()), "get_act", {"act_id": 7})
    assert result.structured_content["act"]["citation"] == "PORTARIA Nº 1763 — DO 12.518 de 2026-11-10, p. 2"
    assert result.structured_content["truncated"] is False
    result = call(build_server(gazette(FakeConn(row=None))), "get_act", {"act_id": 99})
    assert result.is_error and "act 99 not found" in result.content[0].text


def test_an_error_does_not_break_the_next_call():
    server = build_server(gazette())

    async def run():
        async with Client(server) as client:
            bad = await client.call_tool("list_acts", {"since": "2026-11-13", "until": "2026-11-09"})
            good = await client.call_tool("get_act", {"act_id": 7})
            return bad, good

    bad, good = anyio.run(run)
    assert bad.is_error and "must not be after" in bad.content[0].text
    assert not good.is_error


def test_unexpected_error_is_a_generic_tool_error():
    def boom(*args, **kwargs):
        raise RuntimeError("secret detail")

    server = build_server(Gazette(connect=FakeConn, retrieve_fn=boom, embeddings=lambda: object()))
    result = call(server, "search_acts", {"question": "x"})
    assert result.is_error and "internal error in search_acts" in result.content[0].text
    assert "secret detail" not in result.content[0].text


def test_reconnects_once_when_the_connection_is_lost():
    connects = []
    conns = iter([FakeConn(fail_times=1), FakeConn()])
    g = Gazette(connect=lambda: (connects.append(1), next(conns))[1], embeddings=lambda: object())
    assert g.get_act(7).act.act_id == 7
    assert len(connects) == 2


def test_search_passes_the_topic_filter_and_labels_each_act():
    from sentinela.errors import QueryError

    calls = []
    g = gazette(calls=calls)
    result = g.search_acts("água", topic="water-sanitation")
    assert calls[0][1]["topic"] == "water-sanitation"
    assert [hit.act.topics for hit in result.acts] == [["health"], ["health"]]
    with pytest.raises(QueryError, match="unknown topic 'crime'"):
        g.search_acts("água", topic="crime")


def test_act_references_show_null_when_unclassified():
    from sentinela.gazette import queries as q

    class Unclassified(FakeConn):
        def fetchall(self):
            if "SELECT id, topics" in self.sql:
                return [(act_id, None) for act_id in self.params[0]]
            return [self.row]

    act = q.get_act(Unclassified(), 7)
    assert act.act.topics is None


def test_list_acts_tool_passes_the_topic_to_the_query_by_name():
    seen = {}

    class Spy(Gazette):
        def list_acts(self, since, until, act_type=None, department=None, topic=None, limit=50, offset=0):
            seen.update(since=since, until=until, act_type=act_type, department=department,
                        topic=topic, limit=limit, offset=offset)
            from sentinela.gazette.queries import ActList
            return ActList(acts=[], total=0, limit=limit, offset=offset)

    async def run():
        async with Client(build_server(Spy(connect=FakeConn, embeddings=lambda: object()))) as client:
            return await client.call_tool("list_acts", {"since": "2026-11-09", "until": "2026-11-13",
                                                        "topic": "health", "limit": 3})

    result = anyio.run(run)
    assert not result.is_error, result
    assert seen["topic"] == "health" and seen["limit"] == 3 and seen["offset"] == 0
    assert seen["department"] is None and seen["act_type"] is None

from sentinela.agents.tools import MAX_RESULT_CHARS, citations, collect_ids, model_name, openai_tool, result_block, tool_name
from sentinela.gateway.gateway import Outcome, ToolSpec


def spec(name="gazette.get_act"):
    return ToolSpec(name=name, server="gazette", tool=name.split(".")[1], description="Read an act.", input_schema={"type": "object"})


def test_names_round_trip_and_fit_the_model_format():
    assert model_name("gazette.search_acts") == "gazette__search_acts"
    assert tool_name("news__list_news") == "news.list_news"
    assert tool_name(model_name("topics.topic_items")) == "topics.topic_items"


def test_the_offered_tool_carries_the_gateway_schema():
    tool = openai_tool(spec())
    assert tool["function"]["name"] == "gazette__get_act"
    assert tool["function"]["parameters"] == {"type": "object"}


def test_ok_result_is_wrapped_as_untrusted_data():
    out = Outcome(status="ok", tool="gazette.get_act", server="gazette", result={"text": "x"}, flags=[{"pattern": "ignore-instructions", "path": "text", "excerpt": "e"}])
    block = result_block(out)
    assert block.startswith('<untrusted tool="gazette.get_act" status="ok" flags="ignore-instructions">')
    assert block.endswith("</untrusted>")


def test_unavailable_and_invalid_become_a_block_with_the_reason():
    out = Outcome(status="unavailable", tool="news.list_news", server="news", message="server news is unavailable: x")
    assert 'status="unavailable" flags="none"' in result_block(out)
    assert "server news is unavailable: x" in result_block(out)


def test_long_results_are_cut():
    out = Outcome(status="ok", tool="t", server="s", result={"text": "a" * (MAX_RESULT_CHARS * 2)})
    block = result_block(out)
    assert "cut: result longer than the limit" in block and len(block) < MAX_RESULT_CHARS + 300


def test_ids_are_collected_from_nested_results():
    result = {"acts": [{"act_id": 812, "x": {"act_id": 3}}], "articles": [{"article_id": 7}], "total": 9}
    assert collect_ids(result) == {"ato 812", "ato 3", "notícia 7"}


def test_citations_are_parsed_in_order():
    assert citations("Ver [ato 812] e [notícia 7][ato 3].") == ["ato 812", "notícia 7", "ato 3"]


def test_ids_are_found_in_json_text_results():
    assert collect_ids('{"act_id": 812, "articles": [{"article_id": 7}]}') == {"ato 812", "notícia 7"}
    assert collect_ids("texto solto com 812") == set()


def test_grouped_citations_are_split_into_one_per_id():
    assert citations("Atos [atos 1464, 1466 e 1467] e [notícias 3, 4].") == [
        "ato 1464", "ato 1466", "ato 1467", "notícia 3", "notícia 4",
    ]

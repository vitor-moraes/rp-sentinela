"""The planner and the executor get the coverage lines and the rules for dates and empty results."""

from langchain_core.messages import HumanMessage

from sentinela.agents.executor import EXECUTOR_SYSTEM, executor_messages
from sentinela.agents.planner import PLANNER_SYSTEM, coverage_lines, planner_messages
from sentinela.gateway.gateway import Catalog, ToolSpec

NEWS_LINE = "Coverage: news articles published from 2026-12-10 to 2026-12-12."
GAZETTE_LINE = "Coverage: Official Gazette editions published from 2026-11-09 to 2026-11-13."


def _spec(server: str, tool: str) -> ToolSpec:
    return ToolSpec(
        name=f"{server}.{tool}", server=server, tool=tool, description="d", input_schema={"properties": {}},
        read_only=True, destructive=False,
    )


def _catalog(coverage: dict[str, str]) -> Catalog:
    tools = {s.name: s for s in [_spec("gazette", "search_acts"), _spec("news", "list_news"), _spec("topics", "list_topics")]}
    return Catalog(tools=tools, unavailable={}, coverage=coverage)


def test_the_planner_sees_each_servers_coverage_under_the_tools():
    catalog = _catalog({"gazette": GAZETTE_LINE, "news": NEWS_LINE})
    text = planner_messages("Quais notícias?", catalog, [], "2026-12-12")[1].content
    assert text.index("Available tools:") < text.index("Coverage:") < text.index(GAZETTE_LINE)
    assert NEWS_LINE in text


def test_a_server_without_a_coverage_line_is_said_so():
    catalog = _catalog({"gazette": GAZETTE_LINE})
    assert "- topics: no coverage line stated" in coverage_lines(catalog, [])


def test_the_planner_rules_for_news_windows_and_coverage():
    assert "Never copy the period the question gives for the acts into a news step." in PLANNER_SYSTEM
    assert "Do not invent a date window outside it." in PLANNER_SYSTEM
    assert "still plan the step for that source with the period the question gives" in PLANNER_SYSTEM


def test_the_executor_gets_the_coverage_lines():
    messages = executor_messages("q", [], "", coverage={"news": NEWS_LINE, "gazette": GAZETTE_LINE})
    assert NEWS_LINE in messages[1].content and GAZETTE_LINE in messages[1].content


def test_the_executor_gets_no_coverage_block_without_coverage():
    messages = executor_messages("q", [], "")
    assert "Coverage stated" not in messages[1].content


def test_the_executor_rules_cover_empty_results_and_counts():
    assert "say which period you searched" in EXECUTOR_SYSTEM
    assert "Do not say that the information does not exist." in EXECUTOR_SYSTEM
    assert "Do not page through a list to count it again." in EXECUTOR_SYSTEM


def test_the_executor_does_not_count_items_by_group_itself():
    from sentinela.agents.executor import EXECUTOR_SYSTEM

    assert "Do not count items yourself to give totals per date, edition or group" in EXECUTOR_SYSTEM

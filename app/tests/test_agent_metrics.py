from sentinela.agents.graph import Answer
from sentinela.evaluation import agent_metrics as m


def answer(calls=(), text="", citations=(), invalid=()):
    trajectory = [
        {"event": "call", "tool": t, "arguments": a, "planned": True, "status": s}
        for t, a, s in calls
    ]
    return Answer(text=text, status="answered", plan=[], trajectory=trajectory, citations=list(citations),
                  invalid_citations=list(invalid), down_servers=[], replans=0, calls=len(trajectory))


def test_normalize_drops_accents_case_and_spacing():
    assert m.normalize("  Pregão  0127/2026 ") == "pregao 0127/2026"


def test_values_match_across_forms():
    assert m.normalize_value("41.992.588/0001-94") == m.normalize_value("41992588000194")
    assert m.normalize_value("09/11/2026") == m.normalize_value("2026-11-09")
    assert m.normalize_value(7) == "7"


def test_facts_are_found_without_accents_or_case():
    a = answer(text="O pregão 0127/2026 teve total de R$ 551.097,00.")
    assert m.missing_facts(a, ["551.097", "Pregao 0127/2026", "17/11/2026"]) == ["17/11/2026"]


def test_citations_count_only_valid_ones():
    a = answer(citations=["act 1482", "act 999"], invalid=["act 999"])
    assert m.missing_citations(a, {"act 1482": "act 1482"}, {}) == []
    assert m.missing_citations(a, {"act 999": "act 999"}, {}) == ["act 999"]
    assert m.missing_citations(a, {}, {"news 7": "news 7"}) == ["news 7"]


def test_a_server_that_never_answered_ok_is_missing():
    a = answer(calls=[("gazette.query_awards", {}, "ok"), ("news.search_news", {}, "unavailable")])
    assert m.servers_missing(a, ["gazette", "news"]) == ["news"]


def test_efficiency_and_repeats():
    a = answer(calls=[("gazette.get_act", {"act_id": 1}, "ok")] * 4)
    assert m.efficiency(a, 2) == 0.5
    assert m.repeated_calls(a) == 3
    assert m.efficiency(answer(), 2) == 0.0


def test_convergence_uses_the_fewest_calls_of_the_runs():
    assert m.convergence([3, 9]) == (3 / 3 + 3 / 9) / 2
    assert m.convergence([]) == 0.0
    assert m.convergence([3, 0]) == 0.0  # a run with no calls leaves the score at 0


def test_tool_accuracy_checks_selection_parameters_and_validity():
    reference = [{"tool": "topics.topic_items", "args": {"topic": "health"}}]
    a = answer(calls=[("topics.topic_items", {"topic": "saude"}, "error"), ("gazette.get_act", {}, "invalid")])
    checks = m.call_checks(a, allowed=["topics.topic_items"], reference=reference)
    assert checks[0]["parameters"] is False and checks[0]["selection"] is True
    assert checks[1]["selection"] is False and checks[1]["valid"] is False
    assert m.tool_accuracy(checks) == 0.0
    good = answer(calls=[("topics.topic_items", {"topic": "health"}, "ok")])
    assert m.tool_accuracy(m.call_checks(good, ["topics.topic_items"], reference)) == 1.0


def test_cnpj_and_dates_match_in_parameters():
    reference = [{"tool": "gazette.query_awards", "args": {"cnpj": "41992588000194"}}]
    a = answer(calls=[("gazette.query_awards", {"cnpj": "41.992.588/0001-94"}, "ok")])
    assert m.call_checks(a, ["gazette.query_awards"], reference)[0]["parameters"] is True


def test_trajectory_match_in_order_any_order_and_subset():
    a = answer(calls=[("news.search_news", {}, "ok"), ("gazette.search_acts", {}, "ok"), ("news.get_article", {}, "ok")])
    assert m.trajectory_match(a, ["news.search_news", "gazette.search_acts"], ["news.search_news", "gazette.search_acts", "news.get_article"]) == {
        "in_order": True, "any_order": True, "subset": True,
    }
    assert m.trajectory_match(a, ["gazette.search_acts", "news.search_news"], ["news.search_news"])["in_order"] is False
    assert m.trajectory_match(a, ["news.search_news"], ["news.search_news"])["subset"] is False


def test_facts_match_across_number_and_date_formats():
    a = answer(text="The award totals R$ 551,097.00, published on 2026-11-17, total R$ 4,613,563.24.")
    assert m.missing_facts(a, ["551.097", "17/11/2026", "4.613.563,24"]) == []
    assert m.missing_facts(a, ["551.098"]) == ["551.098"]


def test_a_later_page_of_the_same_list_keeps_its_parameters():
    reference = [{"tool": "gazette.list_acts", "args": {"topic": "health"}}]
    a = answer(calls=[("gazette.list_acts", {"topic": "health"}, "ok"), ("gazette.list_acts", {"topic": "health", "offset": 40}, "ok")])
    assert [c["parameters"] for c in m.call_checks(a, ["gazette.list_acts"], reference)] == [True, True]

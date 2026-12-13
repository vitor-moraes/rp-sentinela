"""What the executor is shown of a long result, the ids it may cite, and the text the judge reads."""

import json

from sentinela.agents import executor as ex
from sentinela.agents.tools import MAX_RESULT_CHARS, collect_ids, result_block, shown_text
from sentinela.evaluation import comparison
from sentinela.gateway.gateway import Outcome


def _acts(n: int, total: int | None = None) -> dict:
    acts = [{"act_id": 1000 + i, "title": f"ACT {i} " + "x" * 280, "citation": "c" * 40} for i in range(n)]
    return {"acts": acts, "total": total if total is not None else n, "limit": n, "offset": 0}


def _outcome(result, tool: str = "gazette.list_acts") -> Outcome:
    return Outcome(status="ok", tool=tool, server="gazette", result=result)


def test_a_result_that_fits_is_shown_whole_with_no_note():
    body = shown_text(_outcome(_acts(3)))
    assert json.loads(body)["acts"][2]["act_id"] == 1002
    assert "note" not in json.loads(body)


def test_a_long_list_is_cut_between_whole_items_with_a_note_and_the_offset():
    shown = json.loads(shown_text(_outcome(_acts(52)), offset_hint=True))
    kept = shown["acts"]
    assert 0 < len(kept) < 52
    assert all(item["title"].startswith(f"ACT {i} ") for i, item in enumerate(kept))  # whole items, in order
    assert shown["note"] == f"showing {len(kept)} of 52 acts; call again with offset={len(kept)} for the rest"
    assert len(shown_text(_outcome(_acts(52)), offset_hint=True)) <= MAX_RESULT_CHARS


def test_the_offset_in_the_note_counts_from_the_offset_the_call_asked_for():
    shown = json.loads(shown_text(_outcome(_acts(52, total=120)), start=50, offset_hint=True))
    assert shown["note"].endswith(f"call again with offset={50 + len(shown['acts'])} for the rest")
    assert shown["note"].startswith(f"showing {len(shown['acts'])} of 120 acts")


def test_no_offset_hint_when_the_tool_takes_no_offset():
    shown = json.loads(shown_text(_outcome(_acts(52)), offset_hint=False))
    assert "offset" not in shown["note"]


def test_a_result_without_a_list_is_cut_at_the_limit_as_before():
    body = shown_text(_outcome({"text": "y" * (MAX_RESULT_CHARS + 500)}))
    assert body.endswith("…[cut: result longer than the limit]")


def test_a_text_result_is_shown_as_text_not_quoted_again():
    body = shown_text(_outcome(json.dumps(_acts(2))))
    assert json.loads(body)["acts"][0]["act_id"] == 1000


def test_only_ids_in_the_shown_items_can_be_cited():
    shown = shown_text(_outcome(_acts(52)), offset_hint=True)
    seen = collect_ids(shown)
    assert "act 1000" in seen
    assert "act 1051" not in seen  # cut from what the executor saw


def test_a_cut_text_result_keeps_the_ids_that_are_whole_in_it():
    long_text = json.dumps({"acts": [{"act_id": 7, "t": "z" * 20000}]})
    shown = shown_text(_outcome(long_text, tool="gazette.get_act"))
    assert "act 7" in collect_ids(shown)


def test_the_executor_is_told_to_list_only_what_it_saw():
    assert "list only the items you were shown" in ex.EXECUTOR_SYSTEM
    assert "read the rest with the offset the note gives" in ex.EXECUTOR_SYSTEM


def test_the_judge_reads_up_to_what_the_executor_was_shown_and_more_in_all():
    assert comparison.RESULT_CHARS >= MAX_RESULT_CHARS
    assert comparison.RESULTS_CHARS == 60000


def test_the_judge_reads_what_the_executor_read_without_a_cut_in_the_middle_of_an_act():
    shown = shown_text(_outcome(_acts(52)), offset_hint=True)
    assert len(shown) <= comparison.RESULT_CHARS
    last = json.loads(shown)["acts"][-1]["act_id"]
    assert f'"act_id": {last}' in shown and shown.count('"act_id"') == len(json.loads(shown)["acts"])

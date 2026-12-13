"""Tool access comparison: the no-tools mode of the agents, and tokens summed per run."""

import pytest
from opentelemetry.trace import INVALID_SPAN

from sentinela import telemetry
from sentinela.agents.planner import Plan, Step
from test_agents import FakeExecutor, FakePlanner, call, plan, run, text


def test_without_tools_the_agent_answers_and_the_gateway_is_never_called():
    planner = FakePlanner(plan(notes="general knowledge"))
    executor = FakeExecutor(text("Resposta geral, sem consultar fontes."))
    calls: list = []
    answer = run("pergunta", planner, executor, calls=calls, tools=False)
    assert calls == []
    assert answer.status == "answered" and answer.calls == 0 and answer.plan == []
    assert executor.offered == []  # the executor is offered no tools


def test_without_tools_a_planned_step_is_refused_and_asked_again():
    planner = FakePlanner(plan(("alpha.get", {"act_id": 812})), plan(("alpha.get", {"act_id": 812})))
    executor = FakeExecutor(text("Não sei."))
    calls: list = []
    answer = run("pergunta", planner, executor, calls=calls, tools=False)
    assert answer.status == "error" and calls == []


def test_without_tools_a_tool_call_in_the_reply_is_never_run():
    planner = FakePlanner(plan(notes="general knowledge"))
    executor = FakeExecutor(call("alpha.get", {"act_id": 812}, "c1"))
    calls: list = []
    answer = run("pergunta", planner, executor, calls=calls, tools=False)
    assert calls == []
    assert answer.calls == 0


def _span_record(**tokens):
    telemetry.record_model_call(INVALID_SPAN, operation="chat", model="m", duration_s=0.1, **tokens)


def test_usage_scope_sums_input_and_output_tokens_of_its_calls_only():
    _span_record(input_tokens=100, output_tokens=10)  # outside the scope: not counted
    with telemetry.usage_scope() as usage:
        _span_record(input_tokens=50, output_tokens=5)
        _span_record(input_tokens=70, output_tokens=7)
    _span_record(input_tokens=999, output_tokens=999)  # after the scope: not counted
    assert usage == {"prompt_tokens": 120, "completion_tokens": 12, "missing": 0}


def test_a_call_without_usage_is_counted_as_missing_and_adds_no_tokens():
    with telemetry.usage_scope() as usage:
        _span_record(input_tokens=None, output_tokens=None)
        _span_record(input_tokens=40, output_tokens=4)
    assert usage == {"prompt_tokens": 40, "completion_tokens": 4, "missing": 1}


def test_an_agent_run_reports_the_tokens_of_its_own_calls():
    planner = FakePlanner(plan(notes="general knowledge"))
    executor = FakeExecutor(text("Resposta."))
    answer = run("pergunta", planner, executor, tools=False)
    assert answer.prompt_tokens == 0 and answer.completion_tokens == 0 and answer.usage_complete is True


# --- steps, verdicts and the three scores --------------------------------------------------

from sentinela.agents.graph import Answer  # noqa: E402
from sentinela.evaluation import agent_metrics as m  # noqa: E402
from sentinela.evaluation.agents import load_set  # noqa: E402
from sentinela.evaluation.comparison import (  # noqa: E402
    build_steps,
    eligible_for_trajectory,
    final_verdict,
    scores,
)


def _question(qid: str = "education-procurement-awards"):
    return next(q for q in load_set() if q.id == qid)


def _answer(trajectory: list[dict], text: str = "resposta") -> Answer:
    return Answer(
        text=text,
        status="answered",
        plan=[],
        trajectory=trajectory,
        citations=[],
        invalid_citations=[],
        down_servers=[],
        replans=0,
        calls=len([t for t in trajectory if t.get("event") == "call"]),
    )


def _call(tool: str, status: str = "ok", args: dict | None = None) -> dict:
    return {"event": "call", "tool": tool, "arguments": args or {}, "planned": True, "status": status}


PLAN = {"event": "plan", "steps": ["topics.list_topics", "gazette.query_awards"]}
COMPLETE = {"completed": True, "completion_label": "complete", "checks": {"facts": [], "citations": [], "servers": [], "invalid": []}}


def test_a_repeated_call_is_suboptimal_and_a_refused_one_is_incorrect():
    q = _question()
    answer = _answer([PLAN, _call("gazette.query_awards"), _call("gazette.query_awards"), _call("gazette.query_awards", "refused")])
    steps = build_steps(answer, q, [None, None, None])
    calls = [s for s in steps if s["action"] == "tool_call"]
    assert [c["verdict"] for c in calls] == ["correct", "suboptimal", "incorrect"]


def test_a_server_outage_is_not_counted_as_a_wrong_call():
    q = _question()
    steps = build_steps(_answer([PLAN, _call("gazette.query_awards", "unavailable")]), q, [None])
    assert steps[1]["verdict"] == "correct"


def test_a_call_the_judge_calls_incorrect_is_incorrect():
    q = _question()
    steps = build_steps(_answer([PLAN, _call("topics.topic_items", args={"topic": "saude"})]), q, ["incorrect"])
    assert steps[1]["verdict"] == "incorrect"


def test_a_plan_longer_than_the_reference_is_suboptimal():
    q = _question()
    too_many = [f"a.t{i}" for i in range(q.reference.min_calls + 2)]  # one more than the reference's minimum plus one
    long_plan = {"event": "plan", "steps": too_many}
    steps = build_steps(_answer([long_plan]), q, [])
    assert steps[0]["verdict"] == "suboptimal"


def test_the_three_scores_follow_the_verdicts():
    q = _question()
    clean = build_steps(_answer([PLAN, _call("topics.list_topics"), _call("gazette.query_awards")]), q, [None, None])
    assert scores(clean, COMPLETE) == {"task_completion_score": 5, "step_efficiency_score": 5, "tool_call_accuracy_score": 5}
    wasteful = build_steps(_answer([PLAN, _call("gazette.query_awards"), _call("gazette.query_awards")]), q, [None, None])
    s = scores(wasteful, COMPLETE)
    assert s["step_efficiency_score"] == 4 and s["tool_call_accuracy_score"] == 5  # coherent: a repeat is not an incorrect call
    wrong = build_steps(_answer([PLAN, _call("gazette.query_awards", "invalid")]), q, [None])
    assert scores(wrong, COMPLETE)["tool_call_accuracy_score"] < 5


def test_completion_maps_to_the_scale():
    q = _question()
    steps = build_steps(_answer([PLAN, _call("gazette.query_awards")]), q, [None])
    assert scores(steps, COMPLETE)["task_completion_score"] == 5
    assert scores(steps, {**COMPLETE, "checks": {"facts": ["x"], "citations": [], "servers": [], "invalid": []}})["task_completion_score"] == 4
    assert scores(steps, {"completed": False, "completion_label": "partial", "checks": {}})["task_completion_score"] == 3
    assert scores(steps, {"completed": False, "completion_label": "incomplete", "checks": {}})["task_completion_score"] == 1


def test_a_final_answer_is_incorrect_only_when_incomplete():
    assert final_verdict({"completed": True}) == "correct"
    assert final_verdict({"completed": False, "completion_label": "incomplete"}) == "incorrect"
    assert final_verdict({"completed": False, "completion_label": "partial"}) == "suboptimal"


def test_a_trajectory_needs_both_agents_three_steps_and_two_servers():
    q = _question()
    good = build_steps(_answer([PLAN, _call("topics.list_topics"), _call("gazette.query_awards")]), q, [None, None])
    assert eligible_for_trajectory(good)
    one_server = build_steps(_answer([PLAN, _call("gazette.query_awards"), _call("gazette.get_act")]), q, [None, None])
    assert not eligible_for_trajectory(one_server)
    assert not eligible_for_trajectory(good[:2])


def test_the_test_set_asks_for_two_servers_each_and_all_three_together():
    questions = load_set()
    assert all(len(q.servers) >= 2 for q in questions)
    assert {s for q in questions for s in q.servers} >= {"gazette", "news", "topics"}


# --- the deliverables check ----------------------------------------------------------------------

import json  # noqa: E402
from pathlib import Path  # noqa: E402

from sentinela.evaluation import deliverables as d  # noqa: E402

TEXT = " ".join(["palavra"] * 180)  # 180 words: inside the 150-250 range


def _good_files(directory: Path) -> None:
    servers = [["gazette", "news"], ["topics", "gazette"], ["news", "gazette"], ["topics", "news"], ["gazette", "topics"]]
    comparison, queries, evaluations = [], [], []
    for i, pair in enumerate(servers, 1):
        qid = f"q{i}"
        queries.append({"query_id": qid, "query": f"pergunta {i}"})
        comparison.append(
            {
                "query_id": qid,
                "query": f"pergunta {i}",
                "with_mcp": {
                    "mcp_servers_used": pair,
                    "tool_calls": 2,
                    "metrics": {"accuracy_score": 5, "hallucination_count": 0, "prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
                },
                "without_mcp": {
                    "mcp_servers_used": [],
                    "tool_calls": 0,
                    "metrics": {"accuracy_score": 2, "hallucination_count": 1, "prompt_tokens": 50, "completion_tokens": 5, "total_tokens": 55},
                },
            }
        )
        evaluations.append({"query_id": qid, "task_completion_score": 5, "step_efficiency_score": 5, "tool_call_accuracy_score": 5, "steps_taken": 4, "tool_calls": 2, "rationale": "ok"})
    steps = [
        {"step": 1, "agent": "planner", "action": "plan", "detail": "x", "verdict": "correct"},
        {"step": 2, "agent": "executor", "action": "tool_call", "server": "gazette", "tool": "gazette.query_awards", "arguments": {}, "verdict": "correct"},
        {"step": 3, "agent": "executor", "action": "tool_call", "server": "news", "tool": "news.list_news", "arguments": {}, "verdict": "correct"},
        {"step": 4, "agent": "executor", "action": "final_answer", "detail": "x", "verdict": "correct"},
    ]
    trajectories = [
        {"query_id": "q1", "steps": steps, "scores": {"task_completion_score": 5, "step_efficiency_score": 5, "tool_call_accuracy_score": 5}, "rationale": "cites step 2"},
        {"query_id": "q2", "steps": steps, "scores": {"task_completion_score": 5, "step_efficiency_score": 5, "tool_call_accuracy_score": 5}, "rationale": "cites step 3"},
    ]
    directory.mkdir(parents=True, exist_ok=True)
    (directory / d.COMPARISON).write_text(json.dumps(comparison), encoding="utf-8")
    aggregate = {"task_completion_rate": 1.0, "mean_task_completion_score": 5.0, "mean_step_efficiency_score": 5.0, "mean_tool_call_accuracy_score": 5.0}
    (directory / d.EVALUATION).write_text(json.dumps({"query_evaluations": evaluations, "trajectory_evaluations": trajectories, "aggregate": aggregate}), encoding="utf-8")
    (directory / d.HARDENING).write_text(
        f"{TEXT} governance policy authorization audit", encoding="utf-8"
    )


def _edit(directory: Path, filename: str, change) -> None:
    path = directory / filename
    data = json.loads(path.read_text(encoding="utf-8")) if filename.endswith(".json") else None
    if data is None:
        path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")
        return
    path.write_text(json.dumps(change(data)), encoding="utf-8")


def test_a_consistent_set_of_files_passes_the_check(tmp_path):
    _good_files(tmp_path)
    failures, _ = d.check(tmp_path)
    assert failures == []


def test_a_tool_call_count_that_differs_between_files_fails(tmp_path):
    _good_files(tmp_path)
    _edit(tmp_path, d.EVALUATION, lambda e: {**e, "query_evaluations": [{**e["query_evaluations"][0], "tool_calls": 3}, *e["query_evaluations"][1:]]})
    failures, _ = d.check(tmp_path)
    assert any("must equal with_mcp.tool_calls" in f for f in failures)


def test_a_score_five_next_to_a_suboptimal_step_fails(tmp_path):
    _good_files(tmp_path)

    def make_suboptimal(e):
        trajectory = e["trajectory_evaluations"][0]
        trajectory["steps"][2]["verdict"] = "suboptimal"
        return e

    _edit(tmp_path, d.EVALUATION, make_suboptimal)
    failures, _ = d.check(tmp_path)
    assert any("step_efficiency_score 5 cannot sit with a suboptimal step" in f for f in failures)


def test_a_no_tools_record_that_names_a_server_fails(tmp_path):
    _good_files(tmp_path)

    def cheat(c):
        c[0]["without_mcp"]["mcp_servers_used"] = ["gazette"]
        return c

    _edit(tmp_path, d.COMPARISON, cheat)
    failures, _ = d.check(tmp_path)
    assert any("without_mcp must have mcp_servers_used []" in f for f in failures)


def test_a_missing_server_across_the_file_fails(tmp_path):
    _good_files(tmp_path)

    def drop_topics(c):
        for record in c:
            record["with_mcp"]["mcp_servers_used"] = [s for s in record["with_mcp"]["mcp_servers_used"] if s != "topics"] or ["gazette", "news"]
        return c

    _edit(tmp_path, d.COMPARISON, drop_topics)
    failures, _ = d.check(tmp_path)
    assert any("missing ['topics']" in f for f in failures)


def test_a_wrong_aggregate_fails(tmp_path):
    _good_files(tmp_path)
    _edit(tmp_path, d.EVALUATION, lambda e: {**e, "aggregate": {**e["aggregate"], "task_completion_rate": 0.5}})
    failures, _ = d.check(tmp_path)
    assert any("aggregate.task_completion_rate" in f for f in failures)


def test_the_hardening_paragraph_must_be_one_paragraph_of_the_right_length(tmp_path):
    _good_files(tmp_path)
    (tmp_path / d.HARDENING).write_text(f"{TEXT}\n\n{TEXT} governance policy authorization audit", encoding="utf-8")
    failures, _ = d.check(tmp_path)
    assert any("exactly one paragraph" in f for f in failures)
    (tmp_path / d.HARDENING).write_text("curto governance policy authorization audit", encoding="utf-8")
    failures, _ = d.check(tmp_path)
    assert any("150 to 250 words" in f for f in failures)


def test_fewer_than_two_trajectories_refuses_to_write_the_evaluation():
    runs = [{"query_id": "q1", "tools_enabled": True, "trajectory_eligible": False, "scores": {}, "steps_taken": 1, "tool_calls": 0, "steps": [], "completion_label": "complete", "completion_explanation": ""}]
    with pytest.raises(ValueError, match="at least 2 are needed"):
        d.evaluation_file(runs)


def test_an_unnecessary_call_is_suboptimal_not_wrong():
    q = _question()
    steps = build_steps(_answer([PLAN, _call("gazette.query_awards")]), q, ["unnecessary"])
    assert steps[1]["verdict"] == "suboptimal"


def test_the_call_judge_returns_the_label_and_its_explanation():
    import anyio

    from sentinela.evaluation import agents as ev

    class Judge:
        def with_structured_output(self, schema, method=None):
            return self

        async def ainvoke(self, messages):
            return ev.CallVerdict(explanation="the count was already given", label="unnecessary")

    q = _question()
    verdict = anyio.run(ev.judge_call, Judge(), q, {"tool": "gazette.query_awards", "arguments": {}, "status": "ok"}, [])
    assert (verdict.label, verdict.explanation) == ("unnecessary", "the count was already given")


def test_the_call_verdict_schema_asks_for_the_explanation_first():
    from sentinela.evaluation.agents import CallVerdict

    assert list(CallVerdict.model_fields) == ["explanation", "label"]
    assert CallVerdict.model_fields["label"].annotation == __import__("typing").Literal["correct", "unnecessary", "incorrect"]


def test_the_call_rubric_names_the_three_labels_and_the_order():
    from sentinela.evaluation.agents import CALL_SYSTEM

    assert "Write the explanation first, then the label." in CALL_SYSTEM
    for label in ("correct:", "unnecessary:", "incorrect:"):
        assert label in CALL_SYSTEM


def test_the_accuracy_rubric_does_not_call_an_empty_search_a_hallucination():
    from sentinela.evaluation.comparison import ACCURACY_SYSTEM

    assert "An answer that says a search returned nothing for the period it searched is not a hallucination" in ACCURACY_SYSTEM


def test_a_comparison_record_keeps_each_calls_label_and_explanation():
    import anyio

    from sentinela.evaluation import agents as ev
    from sentinela.evaluation.comparison import JudgedAccuracy, RationaleVerdict, compare

    replies = {
        ev.CompletionVerdict: ev.CompletionVerdict(label="complete", explanation="ok"),
        ev.CallVerdict: ev.CallVerdict(explanation="a reasonable step", label="correct"),
        ev.TrajectoryVerdict: ev.TrajectoryVerdict(score=0.9, explanation="a logical path"),
        JudgedAccuracy: JudgedAccuracy(reason="matches", accuracy_score=5, claims=[]),
        RationaleVerdict: RationaleVerdict(rationale="steps 1 to 3 support the scores"),
    }

    class Judge:
        def with_structured_output(self, schema, method=None):
            self._schema = schema
            return self

        async def ainvoke(self, messages):
            return replies[self._schema]

    class Agent:
        async def run(self, question):
            return _answer([PLAN, _call("topics.list_topics"), _call("gazette.query_awards")], text="resposta")

    record = anyio.run(
        lambda: compare(_question(), {}, tools=True, make_agent=lambda tools: Agent(), judge=Judge())
    )
    assert record["call_judgements"] == [
        {"label": "correct", "explanation": "a reasonable step"},
        {"label": "correct", "explanation": "a reasonable step"},
    ]


def test_only_claims_judged_fabricated_are_counted_as_hallucinations(monkeypatch):
    import anyio

    from sentinela.evaluation import comparison as cmp

    judged = cmp.JudgedAccuracy(
        reason="mostly right",
        accuracy_score=4,
        claims=[
            cmp.Claim(text="a supported figure", fabricated=False),
            cmp.Claim(text="a made-up total", fabricated=True),
        ],
    )

    class Judge:
        def with_structured_output(self, schema, method=None):
            return self

        async def ainvoke(self, messages):
            return judged

    answer = _answer([PLAN, _call("gazette.query_awards")], text="resposta")
    answer.tool_results = ["{}"]
    verdict = anyio.run(lambda: cmp.judge_accuracy(Judge(), _question(), answer, tools=True))
    assert verdict.hallucinations == ["a made-up total"]
    assert verdict.accuracy_score == 4

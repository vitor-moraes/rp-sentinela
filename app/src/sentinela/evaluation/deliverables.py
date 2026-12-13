"""Writes and checks the three deliverables of the tool-access comparison, against the brief.

``make deliverables`` runs every question with tools and without, then writes
``deliverables/mcp_comparison_results.json`` and ``deliverables/evaluation_results.json``.
``make deliverables-check`` validates all three files without calling a model.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

DELIVERABLES = Path(__file__).resolve().parents[4] / "deliverables"
COMPARISON = "mcp_comparison_results.json"
EVALUATION = "evaluation_results.json"
HARDENING = "enterprise_hardening.md"
SERVERS = {"gazette", "news", "topics"}
SCORE_KEYS = ("task_completion_score", "step_efficiency_score", "tool_call_accuracy_score")
VERDICTS = {"correct", "suboptimal", "incorrect"}
AREAS = ("governance", "policy", "authorization", "audit")


def comparison_record(query: dict[str, Any], tools: dict[str, Any], plain: dict[str, Any]) -> dict[str, Any]:
    """One record of the comparison file, from the tool-enabled and the no-tools run of one question."""

    def result(run: dict[str, Any]) -> dict[str, Any]:
        metrics = run["metrics"]
        return {
            "mcp_servers_used": run["mcp_servers_used"],
            "tool_calls": run["tool_calls"],
            "metrics": {
                "accuracy_score": metrics["accuracy_score"],
                "hallucination_count": metrics["hallucination_count"],
                "prompt_tokens": metrics["prompt_tokens"],
                "completion_tokens": metrics["completion_tokens"],
                "total_tokens": metrics["total_tokens"],
            },
        }

    return {"query_id": query["query_id"], "query": query["query"], "with_mcp": result(tools), "without_mcp": result(plain)}


def evaluation_entry(run: dict[str, Any]) -> dict[str, Any]:
    scores = run["scores"]
    explanation = (run.get("completion_explanation") or "").strip()
    return {
        "query_id": run["query_id"],
        **{key: scores[key] for key in SCORE_KEYS},
        "steps_taken": run["steps_taken"],
        "tool_calls": run["tool_calls"],
        "rationale": f"Completion judged {run.get('completion_label')}: {explanation}"[:600],
    }


def trajectory_entry(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "query_id": run["query_id"],
        "steps": run["steps"],
        "scores": {key: run["scores"][key] for key in SCORE_KEYS},
        "rationale": run["trajectory_rationale"],
    }


def evaluation_file(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """The evaluation file from the tool-enabled runs. Refuses to write fewer than two trajectories."""
    tooled = [r for r in runs if r["tools_enabled"]]
    trajectories = [trajectory_entry(r) for r in tooled if r["trajectory_eligible"]]
    if len(trajectories) < 2:
        raise ValueError(f"only {len(trajectories)} run(s) qualify for a trajectory evaluation; at least 2 are needed")
    evaluations = [evaluation_entry(r) for r in tooled]
    count = len(evaluations)
    aggregate = {
        "task_completion_rate": round(sum(e["task_completion_score"] >= 4 for e in evaluations) / count, 2),
        "mean_task_completion_score": round(sum(e["task_completion_score"] for e in evaluations) / count, 2),
        "mean_step_efficiency_score": round(sum(e["step_efficiency_score"] for e in evaluations) / count, 2),
        "mean_tool_call_accuracy_score": round(sum(e["tool_call_accuracy_score"] for e in evaluations) / count, 2),
    }
    return {"query_evaluations": evaluations, "trajectory_evaluations": trajectories, "aggregate": aggregate}


def write(runs: list[dict[str, Any]], queries: list[dict[str, Any]], directory: Path = DELIVERABLES) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    tooled = {r["query_id"]: r for r in runs if r["tools_enabled"]}
    plain = {r["query_id"]: r for r in runs if not r["tools_enabled"]}
    comparison = [comparison_record(q, tooled[q["query_id"]], plain[q["query_id"]]) for q in queries]
    (directory / COMPARISON).write_text(json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    evaluation = evaluation_file([r for r in runs if r["query_id"] in tooled])
    (directory / EVALUATION).write_text(json.dumps(evaluation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# --- the check ---------------------------------------------------------------------------------


def check(directory: Path = DELIVERABLES) -> tuple[list[str], list[str]]:
    """Every rule of the brief for the three files. Returns (failures, warnings)."""
    failures: list[str] = []
    warnings: list[str] = []
    comparison = _load(directory / COMPARISON, failures)
    evaluation = _load(directory / EVALUATION, failures)
    if comparison is not None:
        _check_comparison(comparison, failures, warnings)
    if evaluation is not None:
        _check_evaluation(evaluation, comparison, failures)
    _check_hardening(directory / HARDENING, failures)
    return failures, warnings


def _load(path: Path, failures: list[str]) -> Any:
    if not path.exists():
        failures.append(f"{path.name} is missing")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        failures.append(f"{path.name} is not valid JSON: {error}")
        return None


def _check_comparison(records: Any, failures: list[str], warnings: list[str]) -> None:
    if not isinstance(records, list) or len(records) < 5:
        failures.append(f"{COMPARISON}: needs a list of at least 5 records")
        return
    all_servers: set[str] = set()
    for record in records:
        qid = record.get("query_id", "?")
        with_mcp, without = record.get("with_mcp", {}), record.get("without_mcp", {})
        servers = with_mcp.get("mcp_servers_used", [])
        all_servers |= set(servers)
        if len(set(servers)) < 2:
            failures.append(f"{qid}: with_mcp must use at least 2 distinct servers, uses {servers}")
        if without.get("mcp_servers_used") != [] or without.get("tool_calls") != 0:
            failures.append(f"{qid}: without_mcp must have mcp_servers_used [] and tool_calls 0")
        for name, run in (("with_mcp", with_mcp), ("without_mcp", without)):
            metrics = run.get("metrics", {})
            _check_metrics(f"{qid} {name}", metrics, failures)
        if with_mcp.get("metrics", {}).get("accuracy_score", 0) < without.get("metrics", {}).get("accuracy_score", 0):
            warnings.append(f"{qid}: the tool-enabled run is less accurate than the run without tools")
        if with_mcp.get("metrics", {}).get("hallucination_count", 0) > without.get("metrics", {}).get("hallucination_count", 0):
            warnings.append(f"{qid}: the tool-enabled run hallucinates more than the run without tools")
    missing = SERVERS - all_servers
    if missing:
        failures.append(f"the three servers must all appear across the file; missing {sorted(missing)}")


def _check_metrics(where: str, metrics: dict[str, Any], failures: list[str]) -> None:
    accuracy = metrics.get("accuracy_score")
    if not isinstance(accuracy, (int, float)) or not 1 <= accuracy <= 5:
        failures.append(f"{where}: accuracy_score must be between 1 and 5")
    hallucinations = metrics.get("hallucination_count")
    if not isinstance(hallucinations, int) or hallucinations < 0:
        failures.append(f"{where}: hallucination_count must be a non-negative integer")
    tokens = [metrics.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")]
    if not all(isinstance(t, int) and t >= 0 for t in tokens):
        failures.append(f"{where}: token counts must be integers")
    elif tokens[0] + tokens[1] != tokens[2]:
        failures.append(f"{where}: total_tokens must equal prompt_tokens + completion_tokens")


def _check_evaluation(evaluation: Any, comparison: Any, failures: list[str]) -> None:
    if not isinstance(evaluation, dict):
        failures.append(f"{EVALUATION}: must be a JSON object")
        return
    evaluations = evaluation.get("query_evaluations", [])
    trajectories = evaluation.get("trajectory_evaluations", [])
    query_ids = [r.get("query_id") for r in comparison] if isinstance(comparison, list) else []
    evaluated = [e.get("query_id") for e in evaluations]
    if sorted(evaluated) != sorted(query_ids):
        failures.append("query_evaluations must have exactly one entry per query_id of the comparison file")
    tool_calls = {r.get("query_id"): r.get("with_mcp", {}).get("tool_calls") for r in comparison or []}
    for entry in evaluations:
        qid = entry.get("query_id")
        for key in SCORE_KEYS:
            if not isinstance(entry.get(key), int) or not 1 <= entry[key] <= 5:
                failures.append(f"{qid}: {key} must be an integer from 1 to 5")
        if entry.get("tool_calls") != tool_calls.get(qid):
            failures.append(f"{qid}: tool_calls ({entry.get('tool_calls')}) must equal with_mcp.tool_calls ({tool_calls.get(qid)})")
        if not entry.get("rationale"):
            failures.append(f"{qid}: a rationale is required")
    if len(trajectories) < 2:
        failures.append(f"trajectory_evaluations needs at least 2 entries, has {len(trajectories)}")
    for traj in trajectories:
        _check_trajectory(traj, tool_calls, failures)
    _check_aggregate(evaluation.get("aggregate", {}), evaluations, failures)


def _check_trajectory(traj: dict[str, Any], tool_calls: dict[str, Any], failures: list[str]) -> None:
    qid = traj.get("query_id")
    steps = traj.get("steps", [])
    agents = {s.get("agent") for s in steps}
    calls = [s for s in steps if s.get("action") == "tool_call"]
    if len(steps) < 3 or not {"planner", "executor"} <= agents:
        failures.append(f"{qid}: a trajectory needs at least 3 steps and both the planner and the executor")
    if len({s.get("server") for s in calls}) < 2:
        failures.append(f"{qid}: a trajectory's tool calls must reference at least 2 distinct servers")
    if len(calls) != tool_calls.get(qid):
        failures.append(f"{qid}: the trajectory has {len(calls)} tool_call steps; the query's tool_calls is {tool_calls.get(qid)}")
    if any(s.get("verdict") not in VERDICTS for s in steps):
        failures.append(f"{qid}: every step needs a verdict of correct, suboptimal or incorrect")
    scores = traj.get("scores", {})
    if scores.get("step_efficiency_score") == 5 and any(s.get("verdict") == "suboptimal" for s in steps):
        failures.append(f"{qid}: step_efficiency_score 5 cannot sit with a suboptimal step")
    if scores.get("tool_call_accuracy_score") == 5 and any(c.get("verdict") == "incorrect" for c in calls):
        failures.append(f"{qid}: tool_call_accuracy_score 5 cannot sit with an incorrect tool call")
    if not traj.get("rationale"):
        failures.append(f"{qid}: a trajectory rationale is required")


def _check_aggregate(aggregate: dict[str, Any], evaluations: list[dict[str, Any]], failures: list[str]) -> None:
    if not evaluations:
        return
    count = len(evaluations)
    expected = {
        "task_completion_rate": sum(e["task_completion_score"] >= 4 for e in evaluations) / count,
        "mean_task_completion_score": sum(e["task_completion_score"] for e in evaluations) / count,
        "mean_step_efficiency_score": sum(e["step_efficiency_score"] for e in evaluations) / count,
        "mean_tool_call_accuracy_score": sum(e["tool_call_accuracy_score"] for e in evaluations) / count,
    }
    for key, value in expected.items():
        if not isinstance(aggregate.get(key), (int, float)) or abs(aggregate[key] - value) > 0.01:
            failures.append(f"aggregate.{key} must be {value:.2f} over the {count} queries")


def _check_hardening(path: Path, failures: list[str]) -> None:
    if not path.exists():
        failures.append(f"{HARDENING} is missing")
        return
    text = path.read_text(encoding="utf-8").strip()
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paragraphs) != 1:
        failures.append(f"{HARDENING} must be exactly one paragraph, has {len(paragraphs)}")
        return
    words = len(paragraphs[0].split())
    if not 150 <= words <= 250:
        failures.append(f"{HARDENING} must have 150 to 250 words, has {words}")
    lowered = paragraphs[0].lower()
    missing = [area for area in AREAS if area not in lowered]
    if missing:
        failures.append(f"{HARDENING} must address governance, policy enforcement, fine-grained authorization and audit trails; missing: {', '.join(missing)}")


async def generate(directory: Path = DELIVERABLES) -> None:
    """Run every question with tools and without, judge each run, and write the two JSON files."""
    from sentinela import db, telemetry
    from sentinela.agents.graph import Agent
    from sentinela.agents.planner import structured
    from sentinela.config import get_settings
    from sentinela.evaluation.agents import load_set, resolve
    from sentinela.evaluation.comparison import compare
    from sentinela.gateway.gateway import Gateway
    from sentinela.llm import chat

    settings = get_settings()
    questions = load_set()
    with db.connect() as conn:
        required = resolve(conn, questions)
    telemetry.setup("eval")
    runs: list[dict[str, Any]] = []
    try:
        async with Gateway.from_project() as gateway:

            def make_agent(tools: bool) -> Agent:
                return Agent(gateway, structured(chat(settings.planner_model)), chat(settings.executor_model), tools=tools)

            judge = chat(settings.judge_model)
            for q in questions:
                for tools in (True, False):
                    runs.append(await compare(q, required[q.id], tools=tools, make_agent=make_agent, judge=judge))
    finally:
        telemetry.shutdown()
    write(runs, [{"query_id": q.id, "query": q.question} for q in questions], directory)
    report = Path(__file__).resolve().parents[3] / "evals" / "reports" / f"{datetime.now():%Y%m%d-%H%M%S}-deliverables.json"
    report.write_text(json.dumps({"runs": runs}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"full report: {report}")


def main(argv: list[str] | None = None) -> int:
    import anyio

    args = sys.argv[1:] if argv is None else argv
    if "--generate" in args:
        anyio.run(generate)
    failures, warnings = check()
    for line in warnings:
        print(f"warning: {line}")
    for line in failures:
        print(f"FAIL: {line}")
    if failures:
        return 1
    print("deliverables check: all rules hold")
    return 0


if __name__ == "__main__":
    sys.exit(main())

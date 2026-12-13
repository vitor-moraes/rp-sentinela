"""The tool-access comparison: each question with tools and without, scored on the brief's 1-5 scales.

Each tool-enabled run becomes steps (planner plans, executor calls, executor answers). Every step
gets a verdict from facts we already have plus the call judge. The three 1-5 scores are fixed
functions of those verdicts and of the completion check, so they cannot contradict them.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, Field

from sentinela import telemetry
from sentinela.agents.graph import Answer
from sentinela.evaluation import agent_metrics as m
from sentinela.evaluation.agents import JUDGE_CHARS, MATERIAL_RULE, Question, _judge, _material, score_run

Verdict = Literal["correct", "suboptimal", "incorrect"]
# Gateway statuses that mean the agent made a wrong call. "unavailable" is a server outage, not a wrong call.
WRONG_CALL_STATUSES = {"refused", "invalid", "error"}


class Claim(BaseModel):
    text: str = Field(description="The claim, quoted or closely paraphrased from the answer")
    fabricated: bool = Field(description="True only if the claim is in neither the ground truth nor the tool results")


class JudgedAccuracy(BaseModel):
    reason: str = Field(description="Why, in one or two sentences, before the score")
    accuracy_score: int = Field(ge=1, le=5, description="1 mostly incorrect ... 5 fully correct against the ground truth")
    claims: list[Claim] = Field(default_factory=list, description="The specific claims you checked that are not plainly in the ground truth")


class AccuracyVerdict(BaseModel):
    reason: str
    accuracy_score: int
    hallucinations: list[str] = Field(default_factory=list)  # the claims judged fabricated; their count is hallucination_count


class RationaleVerdict(BaseModel):
    rationale: str = Field(description="Cites step numbers, justifies each score, and proposes at least one improvement")


ACCURACY_SYSTEM = f"""You judge how accurate an agent's answer is, against the ground truth.
{MATERIAL_RULE}
Reply with exactly these three fields: reason (text), accuracy_score (an integer from 1 to 5, required), claims (a list; each item has text and fabricated).
accuracy_score: 5 matches the ground truth fully; 4 minor omissions; 3 partly correct; 2 mostly wrong or mostly missing; 1 wrong or without relevant content.
claims: list the specific facts, entities, numbers, dates or tool outputs in the answer that are not plainly in the ground truth, each with text and fabricated. fabricated is true only when the claim is in neither the ground truth nor the tool results; a claim the tool results support is listed with fabricated false. General statements, and saying that the information is not available, are not hallucinations. An answer that says a search returned nothing for the period it searched is not a hallucination, even when the ground truth has the information for another period. When there are no tool results, judge against the ground truth only."""

RATIONALE_SYSTEM = f"""You write the rationale of a trajectory evaluation of an agent. You receive the steps of the run with their verdicts, the three scores, and the completion label.
{MATERIAL_RULE}
Write a short rationale that cites step numbers, justifies each of the three scores from the verdicts, and proposes at least one concrete improvement. Do not change the scores."""


# The judge sees the whole of what the tools returned, so it can tell a made-up figure from a real one.
RESULT_CHARS = 13000  # per tool result: what the executor was shown, a little above its limit for the note
RESULTS_CHARS = 60000  # all tool results together
JUDGE_ATTEMPTS = 3  # a reply that does not match the schema is asked again, then the error is raised


async def judge_accuracy(judge: BaseChatModel, q: Question, answer: Answer, *, tools: bool) -> AccuracyVerdict:
    results = "\n".join(r[:RESULT_CHARS] for r in answer.tool_results)[:RESULTS_CHARS] if tools else "(no tools in this run)"
    given = "\n".join(answer.context) if tools else "(no tools in this run)"
    body = (
        f"Question: {q.question}\n\nGround truth: {q.answer}\n\n"
        f"What the agent was given and did (coverage, tool descriptions, its calls):\n<material>\n{given[:RESULTS_CHARS]}\n</material>\n\n"
        f"Tool results:\n<material>\n{results}\n</material>\n\n"
        f"Agent answer:\n{_material(answer.text)}"
    )
    error: Exception | None = None
    for _ in range(JUDGE_ATTEMPTS):
        try:
            judged = await _judge(judge, JudgedAccuracy, ACCURACY_SYSTEM, body)  # type: ignore[arg-type]
            return AccuracyVerdict(
                reason=judged.reason,  # type: ignore[attr-defined]
                accuracy_score=judged.accuracy_score,  # type: ignore[attr-defined]
                hallucinations=[c.text for c in judged.claims if c.fabricated],  # type: ignore[attr-defined]
            )
        except Exception as caught:  # the judge's reply did not parse against the schema
            error = caught
    raise RuntimeError(f"the accuracy judge did not return a valid verdict for {q.id}: {error}")


def _call_key(call: dict[str, Any]) -> str:
    return call["tool"] + json.dumps(call.get("arguments") or {}, sort_keys=True, default=str)


def build_steps(answer: Answer, q: Question, call_verdicts: list[str | None]) -> list[dict[str, Any]]:
    """The run as ordered steps, each with its verdict. ``call_verdicts`` are the call judge's labels, in call order."""
    allowed = set(q.reference.allowed)
    min_calls = q.reference.min_calls
    steps: list[dict[str, Any]] = []
    seen: set[str] = set()
    call_index = 0
    for event in answer.trajectory:
        kind = event.get("event")
        if kind == "plan":
            tools = event.get("steps", [])
            verdict: Verdict = "suboptimal" if len(tools) > min_calls + 1 else "correct"
            steps.append(_step(len(steps) + 1, "planner", "plan", verdict, detail="tools: " + ", ".join(tools)))
        elif kind == "plan_failed":
            steps.append(_step(len(steps) + 1, "planner", "plan", "incorrect", detail="; ".join(event.get("problems", []))))
        elif kind == "call":
            label = call_verdicts[call_index] if call_index < len(call_verdicts) else None
            call_index += 1
            key = _call_key(event)
            verdict = _call_verdict(event, label, key in seen, allowed)
            seen.add(key)
            steps.append(
                _step(
                    len(steps) + 1,
                    "executor",
                    "tool_call",
                    verdict,
                    server=m.server_of(event["tool"]),
                    tool=event["tool"],
                    arguments=event.get("arguments") or {},
                )
            )
    steps.append(_step(len(steps) + 1, "executor", "final_answer", "correct", detail=answer.text[:200]))
    return steps


def _call_verdict(call: dict[str, Any], label: str | None, repeated: bool, allowed: set[str]) -> Verdict:
    if call.get("status") in WRONG_CALL_STATUSES or label == "incorrect":
        return "incorrect"
    if call.get("status") == "unavailable":
        return "correct"
    if label == "unnecessary" or repeated or call["tool"] not in allowed:
        return "suboptimal"
    return "correct"


def _step(number: int, agent: str, action: str, verdict: Verdict, **fields: Any) -> dict[str, Any]:
    return {"step": number, "agent": agent, "action": action, **fields, "verdict": verdict}


def final_verdict(scored: dict[str, Any]) -> Verdict:
    if scored.get("completed"):
        return "correct"
    return "incorrect" if scored.get("completion_label") == "incomplete" else "suboptimal"


def scores(steps: list[dict[str, Any]], scored: dict[str, Any]) -> dict[str, int]:
    """The three 1-5 scores, as fixed functions of the step verdicts and the completion check."""
    calls = [s for s in steps if s["action"] == "tool_call"]
    incorrect = sum(s["verdict"] == "incorrect" for s in calls)
    correct = sum(s["verdict"] == "correct" for s in calls)
    suboptimal = sum(s["verdict"] == "suboptimal" for s in steps)
    label = scored.get("completion_label")
    if label == "complete":
        completion = 5 if m.passes_code_checks(scored["checks"]) else 4
    elif label == "partial":
        completion = 3
    else:
        completion = 1
    accuracy = 5 if incorrect == 0 else round(1 + 3 * correct / len(calls))
    return {
        "task_completion_score": completion,
        "step_efficiency_score": max(1, 5 - suboptimal),
        "tool_call_accuracy_score": accuracy,
    }


def eligible_for_trajectory(steps: list[dict[str, Any]]) -> bool:
    """At least 3 steps, both agents, and tool calls on at least 2 servers."""
    agents = {s["agent"] for s in steps}
    servers = {s["server"] for s in steps if s["action"] == "tool_call"}
    return len(steps) >= 3 and {"planner", "executor"} <= agents and len(servers) >= 2


async def judge_rationale(judge: BaseChatModel, q: Question, steps: list[dict[str, Any]], scores_: dict[str, int], label: str | None) -> str:
    body = json.dumps(
        {"question": q.question, "completion_label": label, "scores": scores_, "steps": steps},
        ensure_ascii=False,
        indent=1,
        default=str,
    )
    verdict = await _judge(judge, RationaleVerdict, RATIONALE_SYSTEM, f"<material>\n{body[:JUDGE_CHARS * 2]}\n</material>")
    return verdict.rationale  # type: ignore[attr-defined]


async def compare(
    q: Question,
    required: dict[str, str],
    *,
    tools: bool,
    make_agent,
    judge: BaseChatModel,
) -> dict[str, Any]:
    """One run of a question with tools on or off, judged and scored. One trace per run."""
    with telemetry.root_span("sentinela.eval.comparison_run", **{"eval.query_id": q.id, "eval.tools_enabled": tools}) as root:
        agent = make_agent(tools)
        answer = await agent.run(q.question)
        scored = await score_run(q, required, answer, judge)
        accuracy = await judge_accuracy(judge, q, answer, tools=tools)
        steps = build_steps(answer, q, scored["call_verdicts"])
        shaped = scores(steps, scored)
        rationale = None
        if tools and eligible_for_trajectory(steps):
            rationale = await judge_rationale(judge, q, steps, shaped, scored.get("completion_label"))
        telemetry.set_attributes(
            root.span,
            {
                "eval.accuracy_score": accuracy.accuracy_score,
                "eval.hallucination_count": len(accuracy.hallucinations),
                "eval.task_completion_score": shaped["task_completion_score"],
                "eval.step_efficiency_score": shaped["step_efficiency_score"],
                "eval.tool_call_accuracy_score": shaped["tool_call_accuracy_score"],
            },
        )
    return {
        "query_id": q.id,
        "query": q.question,
        "tools_enabled": tools,
        "answer": answer.text,
        "status": answer.status,
        "tool_calls": len(m.calls_of(answer)),
        "mcp_servers_used": sorted({m.server_of(c["tool"]) for c in m.calls_of(answer) if c.get("status") == "ok"}),
        "metrics": {
            "accuracy_score": accuracy.accuracy_score,
            "hallucination_count": len(accuracy.hallucinations),
            "hallucinations": accuracy.hallucinations,
            "prompt_tokens": answer.prompt_tokens,
            "completion_tokens": answer.completion_tokens,
            "total_tokens": answer.prompt_tokens + answer.completion_tokens,
            "usage_complete": answer.usage_complete,
        },
        "scores": shaped,
        "steps": steps,
        "steps_taken": len(steps),
        "completion_label": scored.get("completion_label"),
        "completion_explanation": scored.get("completion_explanation"),
        "call_judgements": scored.get("call_judgements", []),  # per call: the judge's label and explanation
        "trajectory_rationale": rationale,
        "trajectory_eligible": tools and eligible_for_trajectory(steps),
        "trace_id": root.trace_id,
        "judge_errors": scored.get("judge_errors", []),
    }

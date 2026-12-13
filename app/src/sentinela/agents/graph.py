"""The agent graph: plan, execute, tools, replan and check, over the MCP gateway."""

from __future__ import annotations

import json
import operator
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from sentinela import telemetry
from sentinela.agents.executor import bind_planned, executor_messages
from sentinela.agents.planner import PlanError, PlanFn, plan_question
from sentinela.agents.tools import citations, collect_ids, result_block, shown_text, tool_name
from sentinela.gateway.gateway import Gateway

MAX_CALLS = 10  # tool calls per question, refused and unavailable ones included
MAX_REPLANS = 1
RECURSION_LIMIT = 60


class State(TypedDict, total=False):
    question: str
    today: str
    steps: list[dict[str, Any]]
    notes: str
    planned: list[str]
    messages: Annotated[list[BaseMessage], operator.add]
    trajectory: Annotated[list[dict[str, Any]], operator.add]
    seen: Annotated[list[str], operator.add]
    results: Annotated[list[str], operator.add]  # the text of each successful tool result, for the accuracy judge
    down: list[str]
    replans: int
    calls: int
    replan_needed: bool
    answer: str
    invalid: list[str]
    status: str
    problems: list[str]
    memory: str


@dataclass
class Answer:
    text: str
    status: str  # "answered", "no_answer" or "error"
    plan: list[dict[str, Any]]
    trajectory: list[dict[str, Any]]
    citations: list[str]
    invalid_citations: list[str]
    down_servers: list[str]
    replans: int
    calls: int
    problems: list[str] = field(default_factory=list)
    trace_id: str | None = None
    cost_usd: float = 0.0
    session_id: str | None = None
    memory_turns: int = 0
    memory_episodes: int = 0
    prompt_tokens: int = 0  # the planner and executor calls of this run only; judges are not counted
    completion_tokens: int = 0
    usage_complete: bool = True  # False when a model call reported no usage
    tool_results: list[str] = field(default_factory=list)  # successful tool results, as text
    context: list[str] = field(default_factory=list)  # what the executor was given besides results: coverage, tool descriptions, its calls

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content if isinstance(part, dict))


class Agent:
    """Plans a question, runs the planned tools through the gateway and writes a cited answer."""

    def __init__(self, gateway: Gateway, planner: PlanFn, executor: Any, *, today: str | None = None, tools: bool = True) -> None:
        self.gateway = gateway
        self.tools = tools  # False: the agents answer without any tool, and the gateway is never called
        self.planner = planner
        self.executor = executor
        self.today = today
        self.graph = self._build()

    def _build(self) -> Any:
        graph = StateGraph(State)
        graph.add_node("plan", self._plan)
        graph.add_node("replan", self._replan)
        graph.add_node("execute", self._execute)
        graph.add_node("tools", self._tools)
        graph.add_node("check", self._check)
        graph.add_edge(START, "plan")
        graph.add_conditional_edges("plan", self._after_plan, {"execute": "execute", "end": END})
        graph.add_conditional_edges("replan", self._after_plan, {"execute": "execute", "end": END})
        graph.add_conditional_edges("execute", self._after_execute, {"tools": "tools", "check": "check"})
        graph.add_conditional_edges("tools", self._after_tools, {"replan": "replan", "execute": "execute"})
        graph.add_edge("check", END)
        return graph.compile()

    async def run(self, question: str, *, today: str | None = None, memory: str = "") -> Answer:
        with telemetry.usage_scope() as usage:
            state = await self._invoke(question, today, memory)
        text = state.get("answer", "")
        return Answer(
            text=text,
            status=state.get("status", "answered"),
            plan=state.get("steps", []),
            trajectory=state.get("trajectory", []),
            citations=citations(text),
            invalid_citations=state.get("invalid", []),
            down_servers=state.get("down", []),
            replans=state.get("replans", 0),
            calls=state.get("calls", 0),
            problems=state.get("problems", []),
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            usage_complete=usage["missing"] == 0,
            tool_results=state.get("results", []),
            context=self._context(state),
        )

    def _context(self, state: dict[str, Any]) -> list[str]:
        """The non-result text the executor had: the coverage lines, the descriptions of the planned tools, and its own calls."""
        context: list[str] = []
        if self.tools:
            catalog = self.gateway.catalog()
            context += [f"coverage of {server}: {line}" for server, line in sorted(catalog.coverage.items())]
            for name in sorted({step["tool"] for step in state.get("steps", [])}):
                spec = catalog.tools.get(name)
                if spec is not None:
                    context.append(f"tool {name}: {spec.description}")
        for event in state.get("trajectory", []):
            if event.get("event") == "call":
                context.append(f"call {event['tool']} {json.dumps(event.get('arguments') or {}, ensure_ascii=False)}")
        return context

    async def _invoke(self, question: str, today: str | None, memory: str) -> dict[str, Any]:
        return await self.graph.ainvoke(
            {
                "question": question,
                "memory": memory,
                "today": today or self.today or date.today().isoformat(),
                "messages": [],
                "trajectory": [],
                "seen": [],
                "results": [],
                "down": [],
                "replans": 0,
                "calls": 0,
                "replan_needed": False,
            },
            config={"recursion_limit": RECURSION_LIMIT},
        )

    async def _plan(self, state: State) -> dict[str, Any]:
        with telemetry.span("agent.plan", **{"agent.replan": False}) as span:
            update = await self._plan_step(state)
            span.set_attribute("agent.steps_planned", len(update.get("steps", [])))
            span.set_attribute("agent.status", update.get("status", "planned"))
            return update

    async def _plan_step(self, state: State) -> dict[str, Any]:
        catalog = self.gateway.catalog().read_only()
        down = state.get("down", [])
        try:
            plan = await plan_question(
                self.planner, state["question"], catalog, down, state["today"], memory=state.get("memory", ""), tools=self.tools
            )
        except PlanError as error:
            return {
                "status": "error",
                "answer": "I could not make a plan for this question.",
                "problems": error.problems,
                "trajectory": [{"event": "plan_failed", "problems": error.problems}],
            }
        steps = [step.model_dump() for step in plan.steps]
        update: dict[str, Any] = {
            "steps": steps,
            "notes": plan.notes,
            "planned": [step.tool for step in plan.steps],
            "trajectory": [{"event": "plan", "steps": [s["tool"] for s in steps], "down": list(down)}],
        }
        if state.get("messages"):
            update["messages"] = [
                HumanMessage(
                    f"A server became unavailable: {', '.join(down)}. New plan, without that server, for what is still missing. "
                    "The earlier results are still valid.\n\nPlan:\n"
                    + "\n".join(f"- {s['tool']}: {s['purpose']}" for s in steps)
                    + f"\nWhat to combine in the answer: {plan.notes or '(nothing given)'}"
                )
            ]
        else:
            update["messages"] = executor_messages(
                state["question"], steps, plan.notes, state.get("memory", ""), catalog.coverage if self.tools else None
            )
        return update

    async def _replan(self, state: State) -> dict[str, Any]:
        with telemetry.span("agent.replan", **{"agent.unavailable_servers": ",".join(state.get("down", []))}) as span:
            update = await self._plan_step(state)
            span.set_attribute("agent.steps_planned", len(update.get("steps", [])))
            update["replans"] = state.get("replans", 0) + 1
            update["replan_needed"] = False
            return update

    def _after_plan(self, state: State) -> str:
        return "end" if state.get("status") == "error" else "execute"

    async def _execute(self, state: State) -> dict[str, Any]:
        catalog = self.gateway.catalog().read_only()
        down = state.get("down", [])
        # A plan can use the same tool in several steps; each tool is offered once, because the
        # providers refuse a request whose tool names repeat ("Tool names must be unique").
        specs = [
            catalog.tools[name]
            for name in dict.fromkeys(state.get("planned", []))
            if name in catalog.tools and catalog.tools[name].server not in down
        ]
        model = self.executor if state.get("calls", 0) >= MAX_CALLS else bind_planned(self.executor, specs)
        with telemetry.span("agent.execute", **{"agent.calls_so_far": state.get("calls", 0)}) as span:
            reply = await model.ainvoke(state["messages"])
            span.set_attribute("agent.tool_calls_requested", len(getattr(reply, "tool_calls", None) or []))
        return {"messages": [reply]}

    def _after_execute(self, state: State) -> str:
        last = state["messages"][-1]
        if self.tools and getattr(last, "tool_calls", None) and state.get("calls", 0) < MAX_CALLS:
            return "tools"
        return "check"

    async def _tools(self, state: State) -> dict[str, Any]:
        last = state["messages"][-1]
        planned = set(state.get("planned", []))
        down = list(state.get("down", []))
        calls = state.get("calls", 0)
        went_down = False
        messages: list[BaseMessage] = []
        trajectory: list[dict[str, Any]] = []
        seen: list[str] = []
        results: list[str] = []
        for call in getattr(last, "tool_calls", []):
            if calls >= MAX_CALLS:
                messages.append(ToolMessage("call limit reached; answer with what you already have", tool_call_id=call["id"]))
                continue
            calls += 1
            name = tool_name(call["name"])
            args = call.get("args") or {}
            if name not in planned:
                trajectory.append({"event": "call", "tool": name, "arguments": args, "planned": False, "status": "refused"})
                messages.append(ToolMessage(f"refused: {name} is not in the plan", tool_call_id=call["id"]))
                continue
            outcome = await self.gateway.call(name, args)
            spec = self.gateway.catalog().tools.get(outcome.tool)
            takes_offset = bool(spec and "offset" in (spec.input_schema or {}).get("properties", {}))
            start = int(args.get("offset") or 0) if isinstance(args.get("offset"), int) else 0
            trajectory.append(
                {
                    "event": "call",
                    "tool": name,
                    "arguments": args,
                    "planned": True,
                    "status": outcome.status,
                    "retried": outcome.retried,
                    "flags": len(outcome.flags),
                    "message": outcome.message,
                }
            )
            shown = shown_text(outcome, start=start, offset_hint=takes_offset)
            if outcome.status == "ok":
                seen.extend(sorted(collect_ids(shown)))
                results.append(shown)
            if outcome.status == "unavailable" and outcome.server and outcome.server not in down:
                down.append(outcome.server)
                went_down = True
            messages.append(ToolMessage(result_block(outcome, start=start, offset_hint=takes_offset), tool_call_id=call["id"]))
        return {
            "messages": messages,
            "trajectory": trajectory,
            "seen": seen,
            "results": results,
            "down": down,
            "calls": calls,
            "replan_needed": went_down,
        }

    def _after_tools(self, state: State) -> str:
        if state.get("replan_needed") and state.get("replans", 0) < MAX_REPLANS:
            return "replan"
        return "execute"

    async def _check(self, state: State) -> dict[str, Any]:
        with telemetry.span("agent.check") as span:
            last = state["messages"][-1]
            text = _text(last) if isinstance(last, AIMessage) else ""
            found = set(state.get("seen", []))
            invalid = sorted({c for c in citations(text) if c not in found})
            span.set_attribute("agent.invalid_citations", len(invalid))
            return {
                "answer": text,
                "invalid": invalid,
                "status": "answered" if text.strip() else "no_answer",
            }


def summary(result: Answer) -> dict[str, Any]:
    """The trace attributes that describe a run: what it planned, called, refused and lost."""
    calls = [t for t in result.trajectory if t.get("event") == "call"]
    return {
        "agent.status": result.status,
        "agent.steps_planned": len(result.plan),
        "agent.tool_calls": result.calls,
        "agent.refused_calls": sum(1 for t in calls if t.get("status") == "refused"),
        "agent.replans": result.replans,
        "agent.unavailable_servers": ",".join(result.down_servers),
        "agent.invalid_citations": len(result.invalid_citations),
    }

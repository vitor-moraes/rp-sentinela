"""The planner: reads the question and the catalog and returns a plan. It never calls a tool."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from sentinela.gateway.gateway import Catalog
from sentinela.topics import KEYS, TOPICS

MAX_STEPS = 6
ATTEMPTS = 2  # the first plan, plus one retry with the reason it was refused

SERVER_PURPOSES = {
    "gazette": "acts of the Ribeirão Preto Official Gazette: search, reading one act, listing by period, and tender awards (suppliers, CNPJ, amounts)",
    "news": "ACidade ON news: search by subject, reading one article, and listing by period",
    "topics": "topics (health, water and sanitation, public works, mobility, education, procurement and contracts) with counts and items per topic",
}

PLANNER_SYSTEM = f"""You plan how to answer a question about the Ribeirão Preto Official Gazette (acts) and the ACidade ON news.

Servers:
{chr(10).join(f"- {name}: {purpose}" for name, purpose in SERVER_PURPOSES.items())}

Rules:
1. Write a plan with 1 to {MAX_STEPS} steps. Each step uses exactly one tool from the list.
2. Use only tools from the list. Do not invent names.
3. In "arguments", put every value the question already gives: identifiers such as a CNPJ, names, the date window, the topic key and other filters. For example, a question about awards of the Secretaria de Educação published on 10/11/2026 gives {{"buyer": "Secretaria de Educação", "since": "2026-11-10", "until": "2026-11-10"}}. A step whose purpose names a period or a filter must carry it in "arguments". Leave out only an argument that depends on the result of an earlier step (for example, an act_id), and say in "purpose" which step it comes from.
4. Do not use servers marked as unavailable.
5. In "notes", say what to combine in the final answer and from which sources.
6. You do not call tools. You only write the plan.
7. The "topic" argument accepts only these keys: {", ".join(f"{t.key} ({t.label})" for t in TOPICS)}.
8. Each server may state the dates it holds in a "Coverage:" line. Do not invent a date window outside it. When the question asks a source about a period outside its coverage, still plan the step for that source with the period the question gives: the empty result lets the answer say that nothing was found for that period.
9. A news step gets since or until only when the question gives a period for the news. "Recent" or "latest" means the last days the news coverage holds. Never copy the period the question gives for the acts into a news step.
10. Plan the fewest steps that answer the question. Do not plan a step to confirm, recount or cross-check what another step returns: a count or a total in a result is the answer.
11. Use one search step per source for one subject, with all the question's terms in one query. Do not split a subject into several searches.
"""


class Step(BaseModel):
    tool: str = Field(description="Tool name as listed, for example gazette.search_acts")
    purpose: str = Field(description="One sentence: what this step finds and why")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Arguments known now")


class Plan(BaseModel):
    steps: list[Step] = Field(default_factory=list)
    notes: str = ""


class PlanError(Exception):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


PlanFn = Callable[[list[BaseMessage]], Awaitable[Plan]]


def structured(model: Any) -> PlanFn:
    """A planner function over a chat model, returning a ``Plan``."""
    chain = model.with_structured_output(Plan)

    async def invoke(messages: list[BaseMessage]) -> Plan:
        return await chain.ainvoke(messages)

    return invoke


def _type_of(prop: Mapping[str, Any]) -> str:
    if "enum" in prop:
        return "one of " + "|".join(map(str, prop["enum"]))
    if "type" in prop:
        return str(prop["type"])
    if "anyOf" in prop:
        return "|".join(sorted({_type_of(p) for p in prop["anyOf"]}))
    return "any"


def tool_lines(catalog: Catalog, down: list[str]) -> list[str]:
    lines = []
    for spec in sorted(catalog.tools.values(), key=lambda s: s.name):
        if spec.server in down:
            continue
        schema = spec.input_schema or {}
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        args = ", ".join(f"{k}{'' if k in required else '?'}: {_type_of(v)}" for k, v in props.items())
        first = (spec.description or "").strip().splitlines()[0:1]
        lines.append(f"- {spec.name}({args}) — {first[0] if first else ''}")
    return lines


NO_TOOLS_NOTE = (
    "No tools are available in this run. Plan no steps: answer from general knowledge, "
    "and say in the notes that the answer comes from general knowledge."
)


def planner_messages(question: str, catalog: Catalog, down: list[str], today: str, memory: str = "", tools: bool = True) -> list[BaseMessage]:
    content = f"Today: {today}\n"
    if memory:
        content += f"{memory}\n\n"
    if not tools:
        return [SystemMessage(PLANNER_SYSTEM), HumanMessage(content + f"Question: {question}\n\n{NO_TOOLS_NOTE}")]
    content += f"Question: {question}\n\nAvailable tools:\n" + "\n".join(tool_lines(catalog, down))
    content += "\n\nCoverage:\n" + "\n".join(coverage_lines(catalog, down))
    if down:
        content += f"\n\nServers unavailable right now (do not use): {', '.join(down)}"
    return [SystemMessage(PLANNER_SYSTEM), HumanMessage(content)]


def coverage_lines(catalog: Catalog, down: list[str]) -> list[str]:
    """The Coverage: line of each available server; a server without one is said so."""
    lines = []
    for name in sorted({s.server for s in catalog.tools.values()} - set(down)):
        lines.append(f"- {catalog.coverage[name]}" if name in catalog.coverage else f"- {name}: no coverage line stated")
    return lines or ["- none"]


def validate_plan(plan: Plan, catalog: Catalog, down: list[str], tools: bool = True) -> list[str]:
    if not tools:
        return ["no tools are available in this run; plan no steps"] if plan.steps else []
    if not plan.steps:
        return ["the plan has no steps"]
    problems = []
    if len(plan.steps) > MAX_STEPS:
        problems.append(f"the plan has {len(plan.steps)} steps; the limit is {MAX_STEPS}")
    for i, step in enumerate(plan.steps, 1):
        spec = catalog.tools.get(step.tool)
        server = step.tool.partition(".")[0]
        if spec is None:
            if server in down or server in catalog.unavailable:
                problems.append(f"step {i}: server {server!r} is unavailable")
            else:
                problems.append(f"step {i}: unknown tool {step.tool!r}")
            continue
        props = (spec.input_schema or {}).get("properties", {})
        unknown = [k for k in step.arguments if k not in props]
        if unknown:
            problems.append(f"step {i}: {step.tool} has no argument {', '.join(map(repr, unknown))}")
        topic = step.arguments.get("topic")
        if topic is not None and topic not in KEYS:
            problems.append(f"step {i}: unknown topic {topic!r}; use one of {', '.join(sorted(KEYS))}")
    return problems


async def plan_question(
    invoke: PlanFn,
    question: str,
    catalog: Catalog,
    down: list[str],
    today: str,
    attempts: int = ATTEMPTS,
    memory: str = "",
    tools: bool = True,
) -> Plan:
    """Ask for a plan; if it is refused, ask again once with the reasons. Raises ``PlanError`` if it still fails."""
    messages = planner_messages(question, catalog, down, today, memory, tools)
    problems: list[str] = []
    for _ in range(attempts):
        plan = await invoke(messages)
        problems = validate_plan(plan, catalog, down, tools)
        if not problems:
            return plan
        messages = messages + [
            HumanMessage("The previous plan cannot be used: " + "; ".join(problems) + ". Write another plan."),
        ]
    raise PlanError(problems)

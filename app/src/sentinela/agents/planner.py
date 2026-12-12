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
    "gazette": "atos do Diário Oficial de Ribeirão Preto: busca, leitura de um ato, listagem por período e adjudicações (fornecedores, CNPJ, valores)",
    "news": "notícias do ACidade ON: busca por tema, leitura de um artigo e listagem por período",
    "topics": "tópicos (saúde, água e saneamento, obras, mobilidade, educação, compras e contratos) com contagens e itens por tópico",
}

PLANNER_SYSTEM = f"""Você planeja como responder uma pergunta sobre o Diário Oficial de Ribeirão Preto (atos) e as notícias do ACidade ON.

Servidores:
{chr(10).join(f"- {name}: {purpose}" for name, purpose in SERVER_PURPOSES.items())}

Regras:
1. Escreva um plano com 1 a {MAX_STEPS} passos. Cada passo usa exatamente uma ferramenta da lista.
2. Use somente ferramentas da lista. Não invente nomes.
3. Em "arguments", coloque só os valores que você já conhece pela pergunta. Quando um argumento depender do resultado de um passo anterior (por exemplo, um act_id), deixe-o de fora e diga no "purpose" de qual passo ele vem.
4. Não use servidores marcados como indisponíveis.
5. Em "notes", diga o que combinar na resposta final e de quais fontes.
6. Você não chama ferramentas. Só escreve o plano.
7. O argumento "topic" aceita somente estas chaves: {", ".join(f"{t.key} ({t.label})" for t in TOPICS)}.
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
    if "type" in prop:
        return str(prop["type"])
    if "anyOf" in prop:
        return "|".join(sorted({str(p.get("type", "any")) for p in prop["anyOf"]}))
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


def planner_messages(question: str, catalog: Catalog, down: list[str], today: str) -> list[BaseMessage]:
    content = f"Hoje: {today}\nPergunta: {question}\n\nFerramentas disponíveis:\n" + "\n".join(tool_lines(catalog, down))
    if down:
        content += f"\n\nServidores indisponíveis agora (não use): {', '.join(down)}"
    return [SystemMessage(PLANNER_SYSTEM), HumanMessage(content)]


def validate_plan(plan: Plan, catalog: Catalog, down: list[str]) -> list[str]:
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
) -> Plan:
    """Ask for a plan; if it is refused, ask again once with the reasons. Raises ``PlanError`` if it still fails."""
    messages = planner_messages(question, catalog, down, today)
    problems: list[str] = []
    for _ in range(attempts):
        plan = await invoke(messages)
        problems = validate_plan(plan, catalog, down)
        if not problems:
            return plan
        messages = messages + [
            HumanMessage("O plano anterior não pode ser usado: " + "; ".join(problems) + ". Escreva outro plano."),
        ]
    raise PlanError(problems)

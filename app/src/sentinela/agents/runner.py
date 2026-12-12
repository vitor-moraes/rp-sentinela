"""Run one question through the agents with the real models, inside one trace."""

from __future__ import annotations

from typing import Any

from sentinela import telemetry
from sentinela.agents.graph import Agent, Answer, summary
from sentinela.agents.planner import structured
from sentinela.config import get_settings
from sentinela.gateway.gateway import Gateway
from sentinela.llm import chat


async def traced_run(agent: Agent, question: str, *, today: str | None = None, attributes: dict[str, Any] | None = None) -> Answer:
    """One question is one trace, ``sentinela.agent``, with the model calls and the gateway calls inside it."""
    capture = telemetry.capture_content()
    root_attributes = dict(attributes or {})
    if capture:
        root_attributes["sentinela.question"] = question
    with telemetry.root_span("sentinela.agent", **root_attributes) as root:
        result = await agent.run(question, today=today)
        extra = summary(result)
        if capture:
            extra["sentinela.answer"] = result.text
        telemetry.set_attributes(root.span, extra)
    result.trace_id = root.trace_id
    result.cost_usd = round(root.cost_usd, 8)
    return result


async def ask(question: str, *, today: str | None = None) -> Answer:
    """The real agents: the planner and executor models from settings, the gateway over the project's servers."""
    settings = get_settings()
    async with Gateway.from_project() as gateway:
        agent = Agent(gateway, structured(chat(settings.planner_model)), chat(settings.executor_model))
        return await traced_run(
            agent,
            question,
            today=today,
            attributes={"agent.planner_model": settings.planner_model, "agent.executor_model": settings.executor_model},
        )

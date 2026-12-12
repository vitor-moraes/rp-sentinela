"""Run one question through the agents with the real models, inside one trace."""

from __future__ import annotations

import secrets
from typing import Any

from sentinela import db, telemetry
from sentinela.agents.graph import Agent, Answer, summary
from sentinela.agents.memory import forget_session, recall_episodes, store_episode
from sentinela.agents.planner import structured
from sentinela.agents.session import Session, thread_id
from sentinela.config import get_settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.gateway.gateway import Gateway
from sentinela.llm import chat


def new_session_id() -> str:
    return secrets.token_hex(6)


async def traced_run(
    agent: Agent,
    question: str,
    *,
    today: str | None = None,
    attributes: dict[str, Any] | None = None,
    session: Session | None = None,
) -> Answer:
    """One question is one trace, ``sentinela.agent``, with the model calls and the gateway calls inside it."""
    capture = telemetry.capture_content()
    root_attributes = dict(attributes or {})
    if capture:
        root_attributes["sentinela.question"] = question
    if session is not None:
        root_attributes["agent.session_id"] = session.session_id
    with telemetry.root_span("sentinela.agent", **root_attributes) as root:
        result = await (session.turn(question, today=today) if session else agent.run(question, today=today))
        extra = summary(result)
        extra["agent.memory.enabled"] = session is not None
        extra["agent.memory.turns"] = result.memory_turns
        extra["agent.memory.episodes"] = result.memory_episodes
        if result.session_id:
            extra["agent.session_id"] = result.session_id
        if capture:
            extra["sentinela.answer"] = result.text
        telemetry.set_attributes(root.span, extra)
    result.trace_id = root.trace_id
    result.cost_usd = round(root.cost_usd, 8)
    return result


def _memory_hooks(session_id: str, embedder: OpenRouterEmbeddings, model: str) -> tuple[Any, Any]:
    """The recall and store steps of a session, against the database and the embedding model."""
    settings = get_settings()

    async def recall(question: str) -> list[dict[str, Any]]:
        with telemetry.span("agent.memory.recall", **{"agent.session_id": session_id}) as span:
            vector = embedder.embed_query(question)
            with db.connect_read_only() as conn:
                episodes = recall_episodes(conn, session_id, vector, settings.memory_episodes, settings.memory_min_similarity)
            span.set_attribute("agent.memory.episodes", len(episodes))
        return episodes

    async def store(question: str, answer: Answer) -> None:
        with telemetry.span("agent.memory.store", **{"agent.session_id": session_id}):
            text = f"{question}\n{answer.text}"
            vector = embedder.embed_query(text)
            with db.connect() as conn:
                store_episode(conn, session_id, question, answer.text, answer.citations, vector, model)
                conn.commit()

    return recall, store


async def ask(
    question: str,
    *,
    today: str | None = None,
    session_id: str | None = None,
    memory: bool = True,
) -> Answer:
    """The real agents over the gateway. With ``memory``, the question continues a session and is stored as an episode."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    settings = get_settings()
    attributes = {"agent.planner_model": settings.planner_model, "agent.executor_model": settings.executor_model}
    async with Gateway.from_project() as gateway:
        agent = Agent(gateway, structured(chat(settings.planner_model)), chat(settings.executor_model))
        if not memory:
            return await traced_run(agent, question, today=today, attributes={**attributes, "agent.memory.enabled": False})
        session_id = session_id or new_session_id()
        embedder = OpenRouterEmbeddings()
        recall, store = _memory_hooks(session_id, embedder, settings.embedding_model)
        async with AsyncPostgresSaver.from_conn_string(settings.database_url) as saver:
            await saver.setup()
            session = Session(session_id, agent, saver, recall, store)
            return await traced_run(agent, question, today=today, attributes=attributes, session=session)


async def forget(session_id: str) -> dict[str, Any]:
    """Delete a session's episodes and its checkpoints; returns the counts."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    settings = get_settings()
    with db.connect() as conn:
        deleted = forget_session(conn, session_id)
        conn.commit()
    async with AsyncPostgresSaver.from_conn_string(settings.database_url) as saver:
        await saver.setup()
        await saver.adelete_thread(thread_id(session_id))
    return {"session_id": session_id, "episodes_deleted": deleted}

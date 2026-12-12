"""Runs the digest graph against the real gateway, the database and the Postgres checkpointer.

Gathering goes through the gateway's read tools. Publishing goes through the gateway too, carrying an
approval the workflow only reaches after a reviewer approves. Run bookkeeping is written straight to
``digest_runs``; it is not an action on the platform, so it is not gated.
"""

from __future__ import annotations

import uuid
from typing import Any


from sentinela import db, llm
from sentinela.config import get_settings
from sentinela.digests import queries
from sentinela.digests.workflow import MAX_ARTICLES, Ports, build_graph, pending_review, thread_config
from sentinela.errors import QueryError
from sentinela.gateway import Gateway


class DigestError(RuntimeError):
    pass


async def _gather(gw: Gateway, topic: str, since: str, until: str) -> list[dict[str, Any]]:
    listed = await gw.call("topics.topic_items", {"topic": topic, "since": since, "until": until, "limit": MAX_ARTICLES})
    if listed.status != "ok":
        raise DigestError(listed.message or listed.status)
    articles = []
    for ref in listed.result["articles"]["articles"][:MAX_ARTICLES]:
        got = await gw.call("news.get_article", {"article_id": ref["article_id"]})
        if got.status != "ok":
            continue  # one article that cannot be read is left out; the rest still make a digest
        articles.append({
            "id": got.result["article"]["article_id"],
            "title": got.result["article"]["title"],
            "url": got.result["article"]["url"],
            "text": got.result["text"],
        })
    return articles


async def _publish(gw: Gateway, digest: dict[str, Any]) -> int:
    # Reached only after a reviewer approved this digest in the review step.
    approval = gw.issue_approval("topics.publish_digest", digest)
    done = await gw.call("topics.publish_digest", digest, approval=approval)
    if done.status != "ok":
        raise DigestError(done.message or done.status)
    return int(done.result["id"])


def make_ports(gw: Gateway, topic: str, since: str, until: str) -> Ports:
    async def publish(digest: dict[str, Any]) -> int:
        return await _publish(gw, digest)

    async def record(run_id: str, fields: dict[str, Any]) -> None:
        with db.connect() as conn:
            queries.record_run(conn, run_id, topic, since, until, fields)
            conn.commit()

    async def gather(t: str, s: str, u: str) -> list[dict[str, Any]]:
        return await _gather(gw, t, s, u)

    settings = get_settings()
    return Ports(
        gather=gather, publish=publish, record=record,
        writer=llm.chat(settings.digest_model), judge=llm.chat(settings.digest_model),
    )


async def start(topic: str, since: str, until: str, run_id: str | None = None) -> dict[str, Any]:
    """Run until the review pause, or to an end state. Returns the run id and what it is waiting on."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    run_id = run_id or uuid.uuid4().hex[:12]
    if topic is None or not since or not until:
        raise QueryError("topic, since and until are required")
    async with Gateway.from_project() as gw, AsyncPostgresSaver.from_conn_string(get_settings().database_url) as saver:
        await saver.setup()
        graph = build_graph(make_ports(gw, topic, since, until), saver)
        initial = {"run_id": run_id, "topic": topic, "since": since, "until": until, "rewrites": 0}
        result = await graph.ainvoke(initial, thread_config(run_id))
    return _outcome(run_id, result)


async def resume(run_id: str, decision: str, reason: str | None = None) -> dict[str, Any]:
    """Resume a paused run with a reviewer's decision, from any process."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from langgraph.types import Command

    with db.connect() as conn:
        row = conn.execute("SELECT topic, since_date, until_date FROM digest_runs WHERE run_id = %s", (run_id,)).fetchone()
    if row is None:
        raise QueryError(f"no digest run {run_id!r}")
    topic, since, until = row[0], row[1].isoformat(), row[2].isoformat()
    async with Gateway.from_project() as gw, AsyncPostgresSaver.from_conn_string(get_settings().database_url) as saver:
        graph = build_graph(make_ports(gw, topic, since, until), saver)
        result = await graph.ainvoke(Command(resume={"decision": decision, "reason": reason or ""}), thread_config(run_id))
    return _outcome(run_id, result)


def _outcome(run_id: str, result: dict[str, Any]) -> dict[str, Any]:
    payload = pending_review(result)
    if payload is not None:
        return {"run_id": run_id, "status": "awaiting_review", "review": payload}
    return {"run_id": run_id, "status": result.get("status"), "digest_id": result.get("digest_id")}

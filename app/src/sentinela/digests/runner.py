"""Runs the digest graph against the real gateway, the database and the Postgres checkpointer.

Gathering goes through the gateway's read tools. Publishing and unpublishing go through the gateway too,
carrying an approval that only a human decision issues. Run bookkeeping is written straight to
``digest_runs``; it is not an action on the platform, so it is not gated.

Each call into this module is one trace segment, ``sentinela.digest``: a start, a resume, or an
unpublish. A digest run therefore spans several traces, linked by ``digest.run_id``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sentinela import db, llm, telemetry
from sentinela.config import get_settings
from sentinela.digests import queries
from sentinela.digests.workflow import MAX_ARTICLES, Ports, build_graph, pending_review, thread_config
from sentinela.errors import QueryError
from sentinela.gateway import Gateway


class DigestError(RuntimeError):
    pass


@contextmanager
def segment(name: str, run_id: str, **attributes: Any) -> Iterator[telemetry.RootTrace]:
    """One trace for one step of a digest run, carrying the run id on its root span."""
    with telemetry.root_span("sentinela.digest", **{"digest.segment": name, "digest.run_id": run_id, **attributes}) as root:
        yield root


def trace_attributes(outcome: dict[str, Any], result: dict[str, Any] | None = None, decision: str | None = None) -> dict[str, Any]:
    attributes: dict[str, Any] = {"digest.status": outcome.get("status")}
    if decision is not None:
        attributes["digest.decision"] = decision
    review = pending_review(result) if result is not None else None
    if review is not None:
        attributes.update({
            "digest.articles": len(review["articles"]),
            "digest.score": review["score"],
            "digest.failed": ",".join(review["failed"]),
            "digest.rewrites": review["rewrites"],
        })
    if outcome.get("digest_id") is not None:
        attributes["digest.id"] = outcome["digest_id"]
    return attributes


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
    async def gather(t: str, s: str, u: str) -> list[dict[str, Any]]:
        return await _gather(gw, t, s, u)

    async def publish(digest: dict[str, Any]) -> int:
        return await _publish(gw, digest)

    async def record(run_id: str, fields: dict[str, Any]) -> None:
        with db.connect() as conn:
            queries.record_run(conn, run_id, topic, since, until, fields)
            conn.commit()

    settings = get_settings()
    return Ports(
        gather=gather, publish=publish, record=record,
        writer=llm.chat(settings.digest_model), judge=llm.chat(settings.digest_model),
    )


def _ports_not_needed() -> Ports:
    """For reading a paused run's state: the graph never runs a node, so no port is called."""

    async def refuse(*_args: Any) -> Any:
        raise AssertionError("a state read must not run the graph")

    return Ports(gather=refuse, publish=refuse, record=refuse, writer=None, judge=None)  # type: ignore[arg-type]


async def start(topic: str, since: str, until: str, run_id: str | None = None) -> dict[str, Any]:
    """Run until the review pause, or to an end state, as one traced segment."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    if not topic or not since or not until:
        raise QueryError("topic, since and until are required")
    run_id = run_id or uuid.uuid4().hex[:12]
    with segment("start", run_id, **{"digest.topic": topic, "digest.since": since, "digest.until": until}) as root:
        async with Gateway.from_project() as gw, AsyncPostgresSaver.from_conn_string(get_settings().database_url) as saver:
            await saver.setup()
            graph = build_graph(make_ports(gw, topic, since, until), saver)
            initial = {"run_id": run_id, "topic": topic, "since": since, "until": until, "rewrites": 0}
            result = await graph.ainvoke(initial, thread_config(run_id))
        outcome = _outcome(run_id, result)
        telemetry.set_attributes(root.span, trace_attributes(outcome, result))
    outcome["trace_id"] = root.trace_id
    return outcome


async def resume(run_id: str, decision: str, reason: str | None = None) -> dict[str, Any]:
    """Resume a paused run with a reviewer's decision, from any process, as one traced segment."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from langgraph.types import Command

    if decision not in ("approve", "refuse"):
        raise QueryError("the decision must be approve or refuse")
    if decision == "refuse" and not (reason or "").strip():
        raise QueryError("a refusal needs a reason")
    with db.connect() as conn:
        row = conn.execute("SELECT topic, since_date, until_date FROM digest_runs WHERE run_id = %s", (run_id,)).fetchone()
    if row is None:
        raise QueryError(f"no digest run {run_id!r}")
    topic, since, until = row[0], row[1].isoformat(), row[2].isoformat()
    with segment("resume", run_id, **{"digest.decision": decision}) as root:
        async with Gateway.from_project() as gw, AsyncPostgresSaver.from_conn_string(get_settings().database_url) as saver:
            graph = build_graph(make_ports(gw, topic, since, until), saver)
            result = await graph.ainvoke(Command(resume={"decision": decision, "reason": reason or ""}), thread_config(run_id))
        outcome = _outcome(run_id, result)
        telemetry.set_attributes(root.span, trace_attributes(outcome, result, decision=decision))
    outcome["trace_id"] = root.trace_id
    return outcome


async def review_payload(run_id: str) -> dict[str, Any] | None:
    """What a paused run is waiting on (its text, score and failed criteria), or None."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    async with AsyncPostgresSaver.from_conn_string(get_settings().database_url) as saver:
        graph = build_graph(_ports_not_needed(), saver)
        snapshot = await graph.aget_state(thread_config(run_id))
    for task in snapshot.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return None


async def unpublish(digest_id: int, reason: str) -> dict[str, Any]:
    """Take a published digest out of circulation through the gateway, with a human approval."""
    if not reason.strip():
        raise QueryError("a reason is required to unpublish a digest")
    args = {"digest_id": digest_id, "reason": reason}
    with segment("unpublish", f"digest-{digest_id}", **{"digest.id": digest_id}) as root:
        async with Gateway.from_project() as gw:
            approval = gw.issue_approval("topics.unpublish_digest", args)
            done = await gw.call("topics.unpublish_digest", args, approval=approval)
        if done.status != "ok":
            raise DigestError(done.message or done.status)
        telemetry.set_attributes(root.span, {"digest.status": "unpublished"})
    return {"id": digest_id, "status": "unpublished", "trace_id": root.trace_id}


def _outcome(run_id: str, result: dict[str, Any]) -> dict[str, Any]:
    payload = pending_review(result)
    if payload is not None:
        return {"run_id": run_id, "status": "awaiting_review", "review": payload}
    return {"run_id": run_id, "status": result.get("status"), "digest_id": result.get("digest_id")}

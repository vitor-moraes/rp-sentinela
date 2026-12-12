"""A digest paused in one process resumes in another, through the Postgres checkpointer. Skipped without a database."""

import uuid

import anyio
import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command

from sentinela import db
from sentinela.config import get_settings
from sentinela.digests import workflow as wf
from langchain_core.messages import AIMessage
from sentinela.digests.readability import JudgeReply, JudgeVerdict

OK = JudgeVerdict(passed=True, reason="ok")


class Judge:
    def with_structured_output(self, schema, method=None):
        class Chain:
            async def ainvoke(self, messages):
                return JudgeReply(opening=OK, plain_language=OK)

        return Chain()


class Writer:
    async def ainvoke(self, messages):
        return AIMessage(content="TITLE: Water supply\nSUBTITLE: Water supply in Ribeirão Preto, 10 to 11 December\n\nResumo [article 1].")


class Harness:
    def __init__(self):
        self.published = []

    async def gather(self, topic, since, until):
        return [{"id": 1, "title": "Água", "url": "u1", "text": "Falta de água na zona norte."}]

    async def publish(self, digest):
        self.published.append(digest)
        return 1

    async def record(self, run_id, fields):
        return None

    def ports(self):
        return wf.Ports(gather=self.gather, publish=self.publish, record=self.record, writer=Writer(), judge=Judge())


def database_reachable() -> bool:
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not database_reachable(), reason="no database reachable")


async def pause_then_resume_elsewhere(run_id: str) -> dict:
    url = get_settings().database_url
    async with AsyncPostgresSaver.from_conn_string(url) as saver:
        await saver.setup()
        first = wf.build_graph(Harness().ports(), saver)
        paused = await first.ainvoke(
            {"run_id": run_id, "topic": "health", "since": "2026-12-10", "until": "2026-12-11", "rewrites": 0},
            wf.thread_config(run_id),
        )
        assert wf.pending_review(paused) is not None
    # A new saver and a new graph, as a second process would have them.
    async with AsyncPostgresSaver.from_conn_string(url) as saver:
        second_harness = Harness()
        second = wf.build_graph(second_harness.ports(), saver)
        done = await second.ainvoke(Command(resume={"decision": "approve"}), wf.thread_config(run_id))
        return {"result": done, "published": second_harness.published}


def test_a_paused_digest_resumes_from_another_process_and_publishes_once():
    run_id = f"test-{uuid.uuid4().hex[:10]}"
    outcome = anyio.run(pause_then_resume_elsewhere, run_id)
    assert outcome["result"]["status"] == "published"
    assert len(outcome["published"]) == 1

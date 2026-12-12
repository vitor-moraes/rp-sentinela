"""A session: the turns of one conversation, kept in a LangGraph checkpointer under ``agent:<session id>``.

Each turn runs the agent from a clean state; only the session's history carries over. The
recall and store steps are passed in, so the session itself does no database or model calls.
"""

from __future__ import annotations

import operator
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from sentinela.agents.graph import Agent, Answer
from sentinela.agents.memory import history_entry, limit_history, render_memory

Recall = Callable[[str], Awaitable[list[dict[str, Any]]]]
Store = Callable[[str, Answer], Awaitable[None]]


class SessionState(TypedDict, total=False):
    question: str
    today: str | None
    history: Annotated[list[dict[str, Any]], operator.add]


def thread_id(session_id: str) -> str:
    return f"agent:{session_id}"


class Session:
    def __init__(
        self,
        session_id: str,
        agent: Agent,
        checkpointer: Any,
        recall: Recall,
        store: Store,
    ) -> None:
        self.session_id = session_id
        self.agent = agent
        self.recall = recall
        self.store = store
        self.result: Answer | None = None
        builder = StateGraph(SessionState)
        builder.add_node("turn", self._turn)
        builder.add_edge(START, "turn")
        builder.add_edge("turn", END)
        self.graph = builder.compile(checkpointer=checkpointer)

    async def turn(self, question: str, *, today: str | None = None) -> Answer:
        """Answer one question in this session, with its history and the episodes recalled for it."""
        await self.graph.ainvoke(
            {"question": question, "today": today},
            config={"configurable": {"thread_id": thread_id(self.session_id)}},
        )
        assert self.result is not None
        return self.result

    async def _turn(self, state: SessionState) -> dict[str, Any]:
        question = state["question"]
        history = limit_history(state.get("history", []))
        episodes = await self.recall(question)
        answer = await self.agent.run(question, today=state.get("today"), memory=render_memory(history, episodes))
        answer.session_id = self.session_id
        answer.memory_turns = len(history)
        answer.memory_episodes = len(episodes)
        if answer.status == "answered":
            await self.store(question, answer)
        self.result = answer
        return {"history": [history_entry(question, answer.text, answer.citations)]}

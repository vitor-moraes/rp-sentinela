"""``python -m sentinela.agents``: answer a question with the agents, chat in a session, or forget a session.

See ``make agent``, ``make chat`` and ``make memory-forget``."""

from __future__ import annotations

import argparse
import json
import logging
import sys

import anyio

from sentinela import telemetry
from sentinela.agents.graph import Answer
from sentinela.agents.runner import ask, forget


def report(result: Answer) -> str:
    lines = []
    if result.session_id:
        lines.append(f"Session: {result.session_id} (turns: {result.memory_turns}, episodes: {result.memory_episodes})")
    lines.append("Plan:")
    for i, step in enumerate(result.plan, 1):
        lines.append(f"  {i}. {step['tool']}: {step['purpose']}")
    if result.replans:
        lines.append(f"  (replanned {result.replans}x; unavailable: {', '.join(result.down_servers)})")
    lines.append("\nCalls:")
    for item in result.trajectory:
        if item.get("event") == "call":
            planned = "" if item["planned"] else "  [not in the plan]"
            lines.append(f"  {item['tool']:24} {item['status']:12}{planned}")
    lines.append(f"\nAnswer ({result.status}):\n{result.text or '(no answer)'}")
    if result.citations:
        lines.append("\nCitations: " + ", ".join(f"[{c}]" for c in result.citations))
    if result.invalid_citations:
        lines.append("Citations with no source in the results: " + ", ".join(result.invalid_citations))
    lines.append(f"\nCusto: US$ {result.cost_usd:.4f} · trace: {result.trace_id or 'desligado'}")
    return "\n".join(lines)


def chat(session_id: str | None, memory: bool) -> int:
    """Ask questions one after another in one session until an empty line or ``exit``."""
    session_id = session_id or ""
    print("Chat. An empty line or 'exit' ends it.")
    while True:
        try:
            question = input("> ").strip()
        except EOFError:
            print()
            return 0
        if not question or question.lower() == "exit":
            return 0
        result = anyio.run(_ask, question, session_id, memory)
        session_id = result.session_id or session_id
        print(report(result))
        print()


async def _ask(question: str, session_id: str, memory: bool) -> Answer:
    return await ask(question, session_id=session_id or None, memory=memory)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Answer a question with the planner and executor agents.")
    parser.add_argument("question", nargs="?", help="the question; omit it with --chat")
    parser.add_argument("--session", help="continue this session (its id is printed by each answer)")
    parser.add_argument("--no-memory", action="store_true", help="neither read nor write session or episodic memory")
    parser.add_argument("--chat", action="store_true", help="ask several questions in one session")
    parser.add_argument("--forget", metavar="SESSION", help="delete a session's episodes and history, then exit")
    parser.add_argument("--json", action="store_true", help="print the whole trajectory as JSON")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    telemetry.setup("agent")
    try:
        if args.forget:
            print(json.dumps(anyio.run(forget, args.forget), ensure_ascii=False))
            return 0
        if args.chat:
            return chat(args.session, memory=not args.no_memory)
        if not args.question:
            parser.error("a question is required unless --chat or --forget is given")
        result = anyio.run(_ask, args.question, args.session or "", not args.no_memory)
    finally:
        telemetry.shutdown()
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, default=str) if args.json else report(result))
    return 0 if result.status == "answered" else 1


if __name__ == "__main__":
    raise SystemExit(main())

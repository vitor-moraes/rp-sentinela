"""``python -m sentinela.agents "question" [--json]``: answer one question with the agents (``make agent``)."""

from __future__ import annotations

import argparse
import json
import logging
import sys

import anyio

from sentinela import telemetry
from sentinela.agents.graph import Answer
from sentinela.agents.runner import ask


def report(result: Answer) -> str:
    lines = ["Plano:"]
    for i, step in enumerate(result.plan, 1):
        lines.append(f"  {i}. {step['tool']}: {step['purpose']}")
    if result.replans:
        lines.append(f"  (replanned {result.replans}x; unavailable: {', '.join(result.down_servers)})")
    lines.append("\nChamadas:")
    for item in result.trajectory:
        if item.get("event") == "call":
            planned = "" if item["planned"] else "  [fora do plano]"
            lines.append(f"  {item['tool']:24} {item['status']:12}{planned}")
    lines.append(f"\nAnswer ({result.status}):\n{result.text or '(no answer)'}")
    if result.citations:
        lines.append("\nCitations: " + ", ".join(f"[{c}]" for c in result.citations))
    if result.invalid_citations:
        lines.append("Citations with no source in the results: " + ", ".join(result.invalid_citations))
    lines.append(f"\nCusto: US$ {result.cost_usd:.4f} · trace: {result.trace_id or 'desligado'}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Answer a question with the planner and executor agents.")
    parser.add_argument("question")
    parser.add_argument("--json", action="store_true", help="print the whole trajectory as JSON")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    telemetry.setup("agent")
    try:
        result = anyio.run(ask, args.question)
    finally:
        telemetry.shutdown()
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, default=str) if args.json else report(result))
    return 0 if result.status == "answered" else 1


if __name__ == "__main__":
    raise SystemExit(main())

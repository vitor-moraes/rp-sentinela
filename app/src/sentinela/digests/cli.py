"""Command line for topic digests: start a run, review pending ones, unpublish a digest.

Every decision is a person's: ``review`` asks, and only a clear answer resumes a run. Scores of 4 and above
ask for a yes or no; below 4 the failed criteria are shown and the reviewer must type ``approve`` or
``refuse``. A refusal always needs a reason, and it is passed to the writer for one rewrite.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sentinela import db, telemetry
from sentinela.digests import queries
from sentinela.digests import runner
from sentinela.errors import QueryError

CONFIRM_UNPUBLISH = "unpublish"


def _show(payload: dict) -> None:
    print(f"\n{payload.get('title', '(no title)')}")
    print(payload.get("subtitle", ""))
    print(f"Period: {payload['since']} to {payload['until']}  |  Topic: {payload['topic']}")
    print(f"Readability score: {payload['score']} of 5")
    for criterion in payload["criteria"]:
        mark = "ok  " if criterion["passed"] else "FAIL"
        print(f"  [{mark}] {criterion['name']}: {criterion['reason']}")
    print(f"\n{payload['text']}\n")
    print("Articles cited:")
    for article in payload["articles"]:
        print(f"  [article {article['id']}] {article['title']} — {article['url']}")


def _ask_reason() -> str:
    while True:
        reason = input("Reason for refusal (required): ").strip()
        if reason:
            return reason
        print("Give a reason to refuse.")


def _decide(payload: dict) -> tuple[str, str | None]:
    """Ask one reviewer for a decision. Returns (decision, reason)."""
    _show(payload)
    if payload["score"] >= 4:
        answer = input("Publish this digest? [y/n]: ").strip().lower()
        while answer not in ("y", "n"):
            answer = input("Answer y (publish) or n (refuse): ").strip().lower()
        return ("approve", None) if answer == "y" else ("refuse", _ask_reason())
    print("Failed criteria:", ", ".join(payload["failed"]) or "none")
    answer = input("Type 'approve' or 'refuse': ").strip().lower()
    while answer not in ("approve", "refuse"):
        answer = input("Type exactly 'approve' or 'refuse': ").strip().lower()
    return ("approve", None) if answer == "approve" else ("refuse", _ask_reason())


def _print_outcome(outcome: dict) -> None:
    if outcome["status"] == "awaiting_review":
        print(f"\nRun {outcome['run_id']} is waiting for review. Use: make digest-review id={outcome['run_id']} decision=approve|refuse")
    elif outcome["status"] == "published":
        print(f"Published: digest {outcome['digest_id']} (run {outcome['run_id']})")
    else:
        print(f"Run {outcome['run_id']} ended with status {outcome['status']}")
    if outcome.get("trace_id"):
        print(f"trace: {outcome['trace_id']}")


async def _start(args: argparse.Namespace) -> int:
    outcome = await runner.start(args.topic, args.since, args.until)
    if outcome["status"] == "awaiting_review":
        _show(outcome["review"])
    _print_outcome(outcome)
    return 0


async def _review_one(run_id: str, decision: str | None, reason: str | None) -> dict:
    if decision is None:
        payload = await runner.review_payload(run_id)
        if payload is None:
            raise QueryError(f"run {run_id!r} is not waiting for a review")
        decision, reason = _decide(payload)
    return await runner.resume(run_id, decision, reason)


async def _review(args: argparse.Namespace) -> int:
    if args.id:
        if args.decision is None and args.reason is not None:
            raise QueryError("--reason needs --decision")
        _print_outcome(await _review_one(args.id, args.decision, args.reason))
        return 0
    with db.connect() as conn:
        pending = queries.pending_runs(conn)
    if not pending:
        print("No digest is waiting for review.")
        return 0
    print(f"{len(pending)} digest(s) waiting for review.")
    for run in pending:
        print(f"\n— rodada {run['run_id']}: {run['topic']} {run['since']} a {run['until']}")
        if input("Review now? [y/n]: ").strip().lower() != "y":
            continue
        _print_outcome(await _review_one(run["run_id"], None, None))
    return 0


async def _unpublish(args: argparse.Namespace) -> int:
    if not args.reason.strip():
        raise QueryError("a reason is required to unpublish a digest")
    answer = input(f"Unpublish digest {args.id}? Type '{CONFIRM_UNPUBLISH}' to confirm: ").strip()
    if answer != CONFIRM_UNPUBLISH:
        print("Nada foi despublicado.")
        return 1
    done = await runner.unpublish(args.id, args.reason)
    print(f"Unpublished: digest {done['id']}. trace: {done['trace_id']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinela.digests.cli", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="gather, write, score, and pause for review")
    start.add_argument("--topic", required=True)
    start.add_argument("--since", required=True)
    start.add_argument("--until", required=True)

    review = sub.add_parser("review", help="review pending digests, or one run with --id")
    review.add_argument("--id")
    review.add_argument("--decision", choices=["approve", "refuse"])
    review.add_argument("--reason")

    unpublish = sub.add_parser("unpublish", help="take a published digest out of circulation")
    unpublish.add_argument("--id", type=int, required=True)
    unpublish.add_argument("--reason", required=True)

    args = parser.parse_args(argv)
    telemetry.setup(f"digest-{args.command}")
    try:
        handler = {"start": _start, "review": _review, "unpublish": _unpublish}[args.command]
        return asyncio.run(handler(args))
    except (QueryError, runner.DigestError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    finally:
        telemetry.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())

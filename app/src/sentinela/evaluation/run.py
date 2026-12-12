"""Run the question set end to end and score it on the RAG triad.

    python -m sentinela.evaluation.run [--questions evals/questions.yaml] [-k 5]

Prints a table and writes the full run (chunks, answers, scores and the
judge's reasons) to ``evals/reports/<timestamp>.json`` for review.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
import uuid
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

import yaml
from pydantic import BaseModel

from sentinela import db, telemetry
from sentinela.rag.answer import Answer, answer
from sentinela.config import REPO_ROOT, get_settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.evaluation.triad import abstained, answer_relevance, context_relevance, groundedness
from sentinela.llm import chat
from sentinela.rag.retrieval import Mode, retrieve

EVALS_DIR = REPO_ROOT / "app" / "evals"
logger = logging.getLogger(__name__)


class ExpectedAct(BaseModel):
    date: date
    title: str
    contains: str


class Question(BaseModel):
    id: str
    question: str
    answerable: bool = True
    expected_act: ExpectedAct | None = None
    reference: str | None = None


def load_questions(path: Path) -> list[Question]:
    return [Question.model_validate(item) for item in yaml.safe_load(path.read_text())]


def expected_act_id(conn, expected: ExpectedAct) -> int | None:
    row = conn.execute(
        """
        SELECT a.id FROM acts a JOIN editions e ON e.cespro_id = a.edition_id
        WHERE e.published_on = %s AND a.title = %s AND a.content ILIKE %s
        """,
        (expected.date, expected.title, f"%{expected.contains}%"),
    ).fetchall()
    if len(row) != 1:
        logger.warning("expected act %s matches %d acts; check the question file", expected, len(row))
        return None
    return int(row[0][0])


def _add_usage(total: dict[str, int], usage: dict[str, int]) -> None:
    for key in ("input_tokens", "output_tokens"):
        total[key] = total.get(key, 0) + int(usage.get(key, 0))


def ranking_metrics(results: list[dict]) -> dict:
    """hit@1 and MRR over answerable questions with an expected act; acts sent over all questions."""
    ranked = [r for r in results if r["answerable"] and "expected_act_rank" in r]
    ranks = [r["expected_act_rank"] for r in ranked]
    hits = sum(rank == 1 for rank in ranks)
    mrr = sum(1 / rank for rank in ranks if rank) / len(ranks) if ranks else None
    acts = [r["n_sources"] for r in results]
    return {
        "hit_at_1": f"{hits}/{len(ranks)}",
        "mrr": round(mrr, 3) if mrr is not None else None,
        "acts_per_question": round(sum(acts) / len(acts), 1) if acts else None,
    }


def retrieval_config(k: int, mode: Mode, rerank: bool, top_n: int) -> dict:
    """How the sources were retrieved, for the report."""
    settings = get_settings()
    return {
        "k_chunks": k,
        "retrieval_mode": mode,
        "rerank_enabled": rerank,
        "rerank_model": settings.rerank_model if rerank else None,
        "rerank_candidates": settings.rerank_candidates if rerank else None,
        "rerank_top_n": top_n if rerank else None,
    }


def run(questions_path: Path, k: int, mode: Mode, rerank: bool = False, top_n: int | None = None) -> dict:
    settings = get_settings()
    embeddings = OpenRouterEmbeddings(settings)
    answer_model = chat(settings.chat_model)
    judge = chat(settings.judge_model)
    results = []
    usage: dict[str, int] = {}
    run_id = uuid.uuid4().hex[:12]
    top_n = top_n or settings.rerank_top_n

    with db.connect() as conn:
        for q in load_questions(questions_path):
            started = time.monotonic()
            with telemetry.root_span(
                "sentinela.eval.question",
                **{"eval.run_id": run_id, "eval.question_id": q.id, "eval.answerable": q.answerable,
                   "sentinela.source": "gazette", "sentinela.mode": mode, "sentinela.k": k,
                   "sentinela.rerank.enabled": rerank, "sentinela.rerank.top_n": top_n if rerank else None},
            ) as root:  # fmt: skip
                sources = retrieve(
                    conn, embeddings, q.question, k, mode=mode, rerank=rerank, top_n=top_n
                )
                result: Answer = answer(q.question, sources, answer_model)
                _add_usage(usage, result.usage)

                ctx, grd, rel = (
                    context_relevance(judge, result),
                    groundedness(judge, result),
                    answer_relevance(judge, result),
                )
                expected_id = expected_act_id(conn, q.expected_act) if q.expected_act else None
                act_ids = [s.act_id for s in sources]
                rank = act_ids.index(expected_id) + 1 if expected_id in act_ids else None
                telemetry.set_attributes(root.span, {
                    "eval.context_relevance": ctx.value, "eval.groundedness": grd.value,
                    "eval.answer_relevance": rel.value, "eval.expected_act_rank": rank,
                    "sentinela.sources": len(sources), "sentinela.abstained": result.abstained,
                })  # fmt: skip
            results.append(
                {
                    "id": q.id,
                    "question": q.question,
                    "answerable": q.answerable,
                    "reference": q.reference,
                    "answer": result.text,
                    "abstained": abstained(result),
                    "expected_act_rank": rank,
                    "n_sources": len(sources),
                    "trace_id": root.trace_id,
                    "cost_usd": round(root.cost_usd, 6),
                    "scores": {
                        "context_relevance": asdict(ctx),
                        "groundedness": asdict(grd),
                        "answer_relevance": asdict(rel),
                    },
                    "sources": [
                        {"n": i, "act_id": s.act_id, "citation": s.citation,
                         "whole_act": s.whole_act, "chunk_seqs": s.chunk_seqs,
                         "cited": i in result.cited, "text": s.text}
                        for i, s in enumerate(sources, 1)
                    ],  # fmt: skip
                    "seconds": round(time.monotonic() - started, 1),
                }
            )
            logger.info("%s done in %.1fs", q.id, time.monotonic() - started)

    def mean(metric: str, rows: list[dict]) -> float | None:
        values = [r["scores"][metric]["value"] for r in rows]
        return round(sum(values) / len(values), 3) if values else None

    answerable = [r for r in results if r["answerable"]]
    unanswerable = [r for r in results if not r["answerable"]]
    summary = {
        "context_relevance": mean("context_relevance", answerable),
        "groundedness": mean("groundedness", results),
        "answer_relevance": mean("answer_relevance", answerable),
        "expected_act_found": f"{sum(r['expected_act_rank'] is not None for r in answerable)}/{len(answerable)}",
        "abstained_when_unanswerable": f"{sum(r['abstained'] for r in unanswerable)}/{len(unanswerable)}",
        "abstained_when_answerable": f"{sum(r['abstained'] for r in answerable)}/{len(answerable)}",
        **ranking_metrics(results),
        "cost_usd": round(sum(r["cost_usd"] for r in results), 4),
        "seconds_per_question": round(sum(r["seconds"] for r in results) / max(len(results), 1), 1),
    }
    return {
        "run_id": run_id,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "config": {
            **retrieval_config(k, mode, rerank, top_n),
            "embedding_model": settings.embedding_model,
            "chat_model": settings.chat_model,
            "judge_model": settings.judge_model,
            "questions": str(questions_path),
        },
        "summary": summary,
        "answer_tokens": usage,
        "results": results,
    }


def print_report(report: dict) -> None:
    config = report["config"]
    rerank = (
        f"  rerank top={config['rerank_top_n']} of {config['rerank_candidates']} ({config['rerank_model']})"
        if config.get("rerank_enabled") else ""
    )
    print(f"\nrun {report['run_id']}  mode={config['retrieval_mode']}  k={config['k_chunks']} chunks{rerank}")
    print(f"\n{'question':<30} {'ctx':>5} {'grd':>5} {'ans':>5}  {'act@':>5}  note")
    for r in report["results"]:
        s = r["scores"]
        rank = r["expected_act_rank"] or "-"
        note = "" if r["answerable"] else "unanswerable" + (" ✓ abstained" if r["abstained"] else " ✗ answered")
        if r["answerable"] and r["abstained"]:
            note = "✗ abstained"
        print(
            f"{r['id'][:30]:<30} {s['context_relevance']['value']:>5.2f} "
            f"{s['groundedness']['value']:>5.2f} {s['answer_relevance']['value']:>5.2f}  {rank!s:>5}  {note}"
        )
    print("\nsummary (context and answer relevance over answerable questions only;")
    print("context relevance = share of retrieved acts that are relevant):")
    for key, value in report["summary"].items():
        print(f"  {key:<30} {value}")
    print(f"  {'answer tokens':<30} {report['answer_tokens']}")


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Evaluate retrieval + answers on the RAG triad.")
    parser.add_argument("--questions", type=Path, default=EVALS_DIR / "questions.yaml")
    parser.add_argument("-k", type=int, default=settings.retrieval_k, help="chunks to retrieve")
    parser.add_argument("--mode", choices=["vector", "hybrid"], default=settings.retrieval_mode)
    parser.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=settings.rerank_enabled,
                        help="rerank candidates and keep the best acts (default: RERANK_ENABLED)")
    parser.add_argument("--top", type=int, default=settings.rerank_top_n, help="acts kept after reranking")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
    for noisy in ("httpx", "httpx2", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    telemetry.setup("eval")
    try:
        report = run(args.questions, args.k, args.mode, args.rerank, args.top)
    finally:
        telemetry.shutdown()
    out_dir = EVALS_DIR / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"-rerank{args.top}" if args.rerank else ""
    out = out_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{args.mode}{suffix}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    print_report(report)
    print(f"\nfull report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

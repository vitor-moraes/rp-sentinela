"""Measure the topic classifier against the reference set (``make eval-topics``).

The set (``evals/topics.yaml``) names each act by edition number and a text that occurs in
exactly one of its acts, so it survives re-ingestion. Each act is classified again from the
stored text, and the answer is compared with the expected topics.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from sentinela import db, telemetry, topics
from sentinela.config import REPO_ROOT, get_settings
from sentinela.ingestion.classify import TopicClassifier

logger = logging.getLogger(__name__)

SET_PATH = REPO_ROOT / "app" / "evals" / "topics.yaml"
REPORTS = REPO_ROOT / "app" / "evals" / "reports"


def load_set(path: Path = SET_PATH) -> list[dict[str, Any]]:
    items = yaml.safe_load(path.read_text(encoding="utf-8"))["acts"]
    for item in items:
        unknown = [t for t in item["topics"] if t not in topics.KEYS]
        if unknown:
            raise ValueError(f"{item['edition']} {item['match']!r}: unknown topic(s) {unknown}")
    return items


def score(pairs: Iterable[tuple[set[str], set[str] | None]]) -> dict[str, Any]:
    """Exact-match share, and precision, recall and support per topic.

    Each pair is (expected, predicted); predicted is None for an act left unclassified,
    which counts as a miss for every expected topic.
    """
    pairs = list(pairs)
    exact = sum(1 for expected, predicted in pairs if predicted is not None and predicted == expected)
    per_topic: dict[str, dict[str, Any]] = {}
    for key in [t.key for t in topics.TOPICS]:
        tp = fp = fn = 0
        for expected, predicted in pairs:
            guessed = predicted or set()
            if key in expected and key in guessed:
                tp += 1
            elif key in guessed:
                fp += 1
            elif key in expected:
                fn += 1
        per_topic[key] = {
            "support": tp + fn,
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None,
        }
    return {
        "acts": len(pairs),
        "exact_match": round(exact / len(pairs), 3) if pairs else None,
        "unclassified": sum(1 for _, predicted in pairs if predicted is None),
        "per_topic": per_topic,
    }


def _norm(expr: str) -> str:
    # PDF text often has no-break spaces (U+00A0), which Postgres' \\s does not match.
    return f"regexp_replace(replace({expr}, chr(160), ' '), '\\s+', ' ', 'g')"


def find_act(conn, item: dict[str, Any]) -> tuple[int, str, str, str | None, str]:
    needle = " ".join(item["match"].split())  # line breaks in the stored text count as spaces
    rows = conn.execute(
        f"""
        SELECT a.id, a.title, a.act_type, a.department, a.content
        FROM acts a JOIN editions e ON e.cespro_id = a.edition_id
        WHERE e.number = %s
          AND ({_norm('a.title')} LIKE %s
               OR {_norm('left(a.content, 400)')} LIKE %s)
          AND a.title LIKE %s
        """,
        (item["edition"], f"%{needle}%", f"%{needle}%", item.get("title", "%")),
    ).fetchall()
    if len(rows) != 1:
        raise LookupError(f"{item['edition']} {item['match']!r} matches {len(rows)} acts, expected 1")
    return rows[0]


def run(classifier: TopicClassifier | None = None, path: Path = SET_PATH) -> dict[str, Any]:
    items = load_set(path)
    classifier = classifier or TopicClassifier()
    details = []
    with telemetry.root_span("sentinela.eval.topics", **{"sentinela.topics.model": classifier.model}) as root:
        with db.connect_read_only() as conn:
            found = [(item, find_act(conn, item)) for item in items]
        for item, (_, title, act_type, department, content) in found:
            labels = classifier.classify(title, department, act_type, content)
            expected = set(item["topics"])
            predicted = None if labels.topics is None else set(labels.topics)
            details.append({
                "act": title, "edition": item["edition"], "expected": sorted(expected),
                "predicted": None if predicted is None else sorted(predicted),
                "review": bool(item.get("review")), "error": labels.error,
                "differs": predicted != expected,
            })  # fmt: skip
        result = score([(set(i["topics"]), None if d["predicted"] is None else set(d["predicted"]))
                        for i, d in zip(items, details)])
    result.update({
        "model": classifier.model,
        "cost_usd": round(root.cost_usd, 6),
        "differing": [d for d in details if d["differs"]],
    })
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the topic classifier on the reference set.")
    parser.add_argument("--set", type=Path, default=SET_PATH)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
    telemetry.setup("eval-topics")
    result = run(path=args.set)
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = REPORTS / f"{datetime.now():%Y%m%d-%H%M%S}-topics.json"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nmodel {result['model']}  acts {result['acts']}  unclassified {result['unclassified']}")
    print(f"exact match {result['exact_match']}  cost ${result['cost_usd']:.4f}\n")
    print(f"{'topic':<24}{'support':>8}{'precision':>11}{'recall':>9}")
    for key, row in result["per_topic"].items():
        print(f"{key:<24}{row['support']:>8}{str(row['precision']):>11}{str(row['recall']):>9}")
    print(f"\n{len(result['differing'])} acts differ; see {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

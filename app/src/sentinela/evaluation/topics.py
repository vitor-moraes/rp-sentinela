"""Measure the topic classifier against the reference set (``make eval-topics``).

The set (``evals/topics.yaml``) names each act by edition number and a text that occurs in
exactly one of its acts, and each news article by its URL slug, so it survives re-ingestion.
Each item is classified again from the stored text, and the answer is compared with the
expected topics. Acts and articles are scored separately, since they use different prompts.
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


def load_set(path: Path = SET_PATH) -> dict[str, list[dict[str, Any]]]:
    """{"acts": [...], "news": [...]}; a set without a section has an empty list for it."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    sets = {"acts": data.get("acts") or [], "news": data.get("news") or []}
    for kind, items in sets.items():
        for item in items:
            unknown = [t for t in item["topics"] if t not in topics.KEYS]
            if unknown:
                name = item.get("slug") or f"{item.get('edition')} {item.get('match')!r}"
                raise ValueError(f"{kind} {name}: unknown topic(s) {unknown}")
    return sets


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
        "items": len(pairs),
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


def find_article(conn, item: dict[str, Any]) -> tuple[int, str, list[str], str]:
    rows = conn.execute(
        "SELECT id, title, categories, body_text FROM news_articles WHERE url LIKE %s",
        (f"%/{item['slug']}/%",),
    ).fetchall()
    if len(rows) != 1:
        raise LookupError(f"news {item['slug']!r} matches {len(rows)} articles, expected 1")
    return rows[0]


def _detail(name: str, item: dict[str, Any], labels) -> dict[str, Any]:
    expected = set(item["topics"])
    predicted = None if labels.topics is None else set(labels.topics)
    return {
        "item": name, "expected": sorted(expected),
        "predicted": None if predicted is None else sorted(predicted),
        "review": bool(item.get("review")), "error": labels.error,
        "differs": predicted != expected,
    }  # fmt: skip


def _scored(details: list[dict[str, Any]]) -> dict[str, Any]:
    result = score([
        (set(d["expected"]), None if d["predicted"] is None else set(d["predicted"])) for d in details
    ])  # fmt: skip
    result["differing"] = [d for d in details if d["differs"]]
    return result


def run(classifier: TopicClassifier | None = None, path: Path = SET_PATH) -> dict[str, Any]:
    sets = load_set(path)
    classifier = classifier or TopicClassifier()
    with telemetry.root_span("sentinela.eval.topics", **{"sentinela.topics.model": classifier.model}) as root:
        with db.connect_read_only() as conn:
            acts = [(item, find_act(conn, item)) for item in sets["acts"]]
            articles = [(item, find_article(conn, item)) for item in sets["news"]]
        act_details = [
            _detail(f"{item['edition']} {title}", item, classifier.classify(title, department, act_type, content))
            for item, (_, title, act_type, department, content) in acts
        ]
        news_details = [
            _detail(title, item, classifier.classify_article(title, categories or [], body))
            for item, (_, title, categories, body) in articles
        ]
    return {
        "model": classifier.model,
        "cost_usd": round(root.cost_usd, 6),
        "acts": _scored(act_details),
        "news": _scored(news_details),
    }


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

    print(f"\nmodel {result['model']}  cost ${result['cost_usd']:.4f}")
    for kind in ("acts", "news"):
        part = result[kind]
        if not part["items"]:
            continue
        print(f"\n{kind}: {part['items']} items  exact match {part['exact_match']}  "
              f"unclassified {part['unclassified']}  differ {len(part['differing'])}")
        print(f"{'topic':<24}{'support':>8}{'precision':>11}{'recall':>9}")
        for key, row in part["per_topic"].items():
            print(f"{key:<24}{row['support']:>8}{str(row['precision']):>11}{str(row['recall']):>9}")
    print(f"\nfull report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

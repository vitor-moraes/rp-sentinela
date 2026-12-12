"""Ingest Diário Oficial editions into Postgres + pgvector.

For each edition in the date window: download the PDF, split it into acts,
mask CPFs, chunk, embed and store, all in one transaction. Editions already
in the database are skipped unless ``--force`` is given.

    python -m sentinela.ingestion.pipeline --since 2026-11-10 [--until 2026-11-13] [--force]
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any
from datetime import date
from pathlib import Path

import numpy as np
import psycopg

from sentinela import db, telemetry
from sentinela.config import get_settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.topics import TOPICS_VERSION
from sentinela.ingestion.acts import Act, split_acts
from sentinela.ingestion.awards import AwardRecord, extract_awards
from sentinela.ingestion.chunking import chunk_act
from sentinela.ingestion.classify import Labels, TopicClassifier, classify_all
from sentinela.ingestion.download import Edition, GazetteClient, GazetteStore
from sentinela.ingestion.parse import parse_pdf
from sentinela.ingestion.pii import CPF_MASK, mask_cpf
from sentinela.ingestion.tables import is_table_header, restructure_awards

logger = logging.getLogger(__name__)

SOURCE = "gazette"  # value of the rag.source attribute and metric label


@dataclass(frozen=True, slots=True)
class PreparedAct:
    act: Act
    title: str  # masked
    content: str  # masked
    chunks: list[str]
    supplier_blocks: int = 0
    totals_mismatches: int = 0
    cpfs_masked: int = 0
    award_table: bool = False  # the act has an award table header
    awards: list[AwardRecord] = field(default_factory=list)
    award_reason: str | None = None  # why an award table produced no records
    labels: Labels | None = None  # topics; labels.topics is None when not classified

    def embedding_inputs(self) -> list[str]:
        """Chunks after the first lose the act's title, so it is added back for the embedding."""
        header = " — ".join(part for part in (self.act.department, self.title) if part)
        return [c if c.startswith(self.title) else f"{header}\n{c}" for c in self.chunks]


def prepare_acts(
    pdf: Path, embeddings: OpenRouterEmbeddings, classifier: TopicClassifier | None = None
) -> list[PreparedAct]:
    with telemetry.span("parse") as current:
        lines = parse_pdf(pdf)
        current.set_attribute("sentinela.lines", len(lines))
        current.set_attribute("sentinela.pages", max((line.page for line in lines), default=0))
    with telemetry.span("split_acts") as current:
        acts = split_acts(lines)
        current.set_attribute("sentinela.acts", len(acts))
    with telemetry.span("prepare_acts") as current:
        prepared = [_prepare(act, embeddings) for act in acts]
        prepared = _classify(prepared, classifier or TopicClassifier())
        telemetry.set_attributes(current, {
            "sentinela.supplier_blocks": sum(p.supplier_blocks for p in prepared),
            "sentinela.totals_mismatches": sum(p.totals_mismatches for p in prepared),
            "sentinela.cpfs_masked": sum(p.cpfs_masked for p in prepared),
            "sentinela.chunks": sum(len(p.chunks) for p in prepared),
            "sentinela.awards": sum(len(p.awards) for p in prepared),
            "sentinela.award_items": sum(len(a.items) for p in prepared for a in p.awards),
            "sentinela.award_acts_failed": sum(p.award_table and bool(p.award_reason) for p in prepared),
        })  # fmt: skip
    return prepared


def _prepare(act: Act, embeddings: OpenRouterEmbeddings) -> PreparedAct:
    # Tender award tables: put each supplier above its own rows before anything else.
    lines, tables = restructure_awards(act.lines)
    blocks = tables.blocks if tables else []
    mismatches = 0
    for block in blocks:
        if not block.totals_match:
            mismatches += 1
            logger.warning(
                "%s p.%d: rows of %s add up to %s, VALOR EMPRESA says %s",
                act.title, act.page_start, block.name, block.rows_total, block.total,
            )  # fmt: skip
    award_table = any(is_table_header(line) for line in act.lines)
    extraction = extract_awards(tables) if award_table else None
    awards = extraction.records if extraction else []
    award_reason = extraction.reason if extraction else None
    if award_reason:
        logger.warning("%s p.%d: awards not stored: %s", act.title, act.page_start, award_reason)
    raw = "\n".join(lines)
    content = mask_cpf(raw)
    masked = content.count(CPF_MASK) - raw.count(CPF_MASK)
    chunks = chunk_act(content.splitlines(), embeddings)
    return PreparedAct(
        act, mask_cpf(act.title), content, chunks, len(blocks), mismatches, masked,
        award_table=award_table, awards=awards, award_reason=award_reason,
    )  # fmt: skip


def _classify(prepared: list[PreparedAct], classifier: TopicClassifier) -> list[PreparedAct]:
    labels = classify_all(
        [(p.title, p.act.department, p.act.act_type, p.content) for p in prepared], classifier
    )
    for label in labels:
        if label.topics is None:
            telemetry.ingest_classified.add(1, {"sentinela.outcome": "failed"})
            continue
        telemetry.ingest_classified.add(1, {"sentinela.outcome": "classified"})
        for key in label.topics or ["none"]:
            telemetry.ingest_topics.add(1, {"sentinela.topic": key})
    return [replace(p, labels=label) for p, label in zip(prepared, labels)]


def ingest_edition(
    conn: psycopg.Connection,
    edition: Edition,
    pdf: Path,
    embeddings: OpenRouterEmbeddings,
    classifier: TopicClassifier | None = None,
) -> dict[str, int]:
    """Store one edition and return counts for the log. The caller owns the transaction."""
    prepared = prepare_acts(pdf, embeddings, classifier)
    inputs = [text for p in prepared for text in p.embedding_inputs()]
    with telemetry.span("embed", **{"sentinela.chunks": len(inputs)}):
        vectors = embeddings.embed_array(inputs)

    with telemetry.span("store", **{"sentinela.acts": len(prepared), "sentinela.chunks": len(inputs)}):
        _store(conn, edition, pdf, prepared, vectors, embeddings.model)
    return {
        "acts": len(prepared),
        "chunks": len(inputs),
        "supplier_blocks": sum(p.supplier_blocks for p in prepared),
        "totals_mismatches": sum(p.totals_mismatches for p in prepared),
        "cpfs_masked": sum(p.cpfs_masked for p in prepared),
        "awards": sum(len(p.awards) for p in prepared),
        "award_items": sum(len(a.items) for p in prepared for a in p.awards),
        "award_acts_parsed": sum(p.award_table and not p.award_reason for p in prepared),
        "award_acts_failed": sum(p.award_table and bool(p.award_reason) for p in prepared),
        "acts_classified": sum(p.labels is not None and p.labels.topics is not None for p in prepared),
        "acts_unclassified": sum(p.labels is not None and p.labels.topics is None for p in prepared),
    }


def _topic_columns(labels: Labels | None) -> dict[str, Any]:
    if labels is None or labels.topics is None:
        return {"topics": None, "topics_model": None, "topics_version": None}
    return {"topics": labels.topics, "topics_model": labels.model, "topics_version": TOPICS_VERSION}


def _store(
    conn: psycopg.Connection,
    edition: Edition,
    pdf: Path,
    prepared: list[PreparedAct],
    vectors: np.ndarray,
    model: str,
) -> None:
    db.insert_edition(conn, edition, pdf)
    offset = 0
    for p in prepared:
        act_id = db.insert_act(
            conn, edition.cespro_id,
            seq=p.act.seq, section=p.act.section, department=p.act.department,
            act_type=p.act.act_type, title=p.title,
            page_start=p.act.page_start, page_end=p.act.page_end, content=p.content,
            **_topic_columns(p.labels),
        )  # fmt: skip
        db.insert_awards(conn, edition.cespro_id, act_id, p.awards)
        n = len(p.chunks)
        db.insert_chunks(
            conn, edition.cespro_id, act_id, p.chunks, vectors[offset : offset + n], model,
        )  # fmt: skip
        offset += n


def _download(client: GazetteClient, store: GazetteStore, edition: Edition) -> Path:
    with telemetry.span("download") as current:
        cached = store.has(edition)
        pdf = store.pdf_path(edition) if cached else store.save(client, edition)
        telemetry.set_attributes(current, {"sentinela.cached": cached, "sentinela.bytes": pdf.stat().st_size})
        return pdf


def record_award_metrics(stats: dict[str, int], source: str) -> None:
    """Count award acts by outcome and awards stored, for one stored edition."""
    labels = {"sentinela.source": source}
    telemetry.ingest_award_acts.add(stats["award_acts_parsed"], {**labels, "sentinela.outcome": "parsed"})
    telemetry.ingest_award_acts.add(stats["award_acts_failed"], {**labels, "sentinela.outcome": "failed"})
    telemetry.ingest_awards.add(stats["awards"], labels)


def run(since: date, until: date, *, force: bool = False) -> int:
    settings = get_settings()
    client = GazetteClient()
    store = GazetteStore(settings.data_dir)
    embeddings = OpenRouterEmbeddings(settings)
    failures = done = skipped = 0

    with db.connect() as conn:
        for edition in client.editions(since, until):
            label = f"{edition.published_on} #{edition.number} ({edition.cespro_id})"
            started = time.monotonic()
            with telemetry.root_span("ingest.document", **{
                "sentinela.source": SOURCE, "gazette.cespro_id": edition.cespro_id,
                "gazette.number": edition.number, "gazette.published_on": edition.published_on,
                "gazette.is_extra": edition.is_extra,
            }) as root:  # fmt: skip
                status, failure = "ingested", None
                if db.edition_exists(conn, edition.cespro_id) and not force:
                    status = "skipped"
                else:
                    try:
                        pdf = _download(client, store, edition)
                        with conn.transaction():
                            db.delete_edition(conn, edition.cespro_id)
                            stats = ingest_edition(conn, edition, pdf, embeddings)
                    except Exception as error:
                        telemetry.mark_error(root.span, error)
                        status, failure = "failed", error
                root.span.set_attribute("sentinela.status", status)
            labels = {"sentinela.source": SOURCE}
            telemetry.ingest_documents.add(1, {**labels, "sentinela.status": status})
            if status == "skipped":
                logger.info("skip %s: already ingested", label)
                skipped += 1
                continue
            if status == "failed":
                logger.error("failed %s", label, exc_info=failure)
                failures += 1
                continue
            telemetry.ingest_chunks.add(stats["chunks"], labels)
            record_award_metrics(stats, SOURCE)
            telemetry.ingest_duration.record(root.duration_s, labels)
            done += 1
            logger.info(
                "ingested %s: %d acts, %d chunks, %d supplier blocks (%d totals mismatches), "
                "%d awards with %d items (%d award acts failed) in %.1fs",
                label, stats["acts"], stats["chunks"], stats["supplier_blocks"],
                stats["totals_mismatches"], stats["awards"], stats["award_items"],
                stats["award_acts_failed"], time.monotonic() - started,
            )  # fmt: skip

    logger.info("done: %d ingested, %d skipped, %d failed", done, skipped, failures)
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest Diário Oficial editions into pgvector.")
    parser.add_argument("--since", type=date.fromisoformat, required=True, help="YYYY-MM-DD")
    parser.add_argument("--until", type=date.fromisoformat, help="YYYY-MM-DD (default: --since)")
    parser.add_argument("--force", action="store_true", help="re-ingest editions already stored")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    until = args.until or args.since
    if until < args.since:
        parser.error("--until is before --since")

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    for noisy in ("httpx", "httpx2", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    telemetry.setup("ingest")
    try:
        return run(args.since, until, force=args.force)
    finally:
        telemetry.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())

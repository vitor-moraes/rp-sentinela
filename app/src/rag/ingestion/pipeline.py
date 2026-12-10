"""Ingest Diário Oficial editions into Postgres + pgvector.

For each edition in the date window: download the PDF, split it into acts,
mask CPFs, chunk, embed and store, all in one transaction. Editions already
in the database are skipped unless ``--force`` is given.

    python -m rag.ingestion.pipeline --since 2026-11-10 [--until 2026-11-13] [--force]
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg

from rag import db
from rag.config import get_settings
from rag.embeddings import OpenRouterEmbeddings
from rag.ingestion.acts import Act, split_acts
from rag.ingestion.chunking import chunk_act
from rag.ingestion.download import Edition, GazetteClient, GazetteStore
from rag.ingestion.parse import parse_pdf
from rag.ingestion.pii import mask_cpf
from rag.ingestion.tables import restructure_awards

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PreparedAct:
    act: Act
    title: str  # masked
    content: str  # masked
    chunks: list[str]
    supplier_blocks: int = 0
    totals_mismatches: int = 0

    def embedding_inputs(self) -> list[str]:
        """Chunks after the first lose the act's title, so it is added back for the embedding."""
        header = " — ".join(part for part in (self.act.department, self.title) if part)
        return [c if c.startswith(self.title) else f"{header}\n{c}" for c in self.chunks]


def prepare_acts(pdf: Path, embeddings: OpenRouterEmbeddings) -> list[PreparedAct]:
    prepared = []
    for act in split_acts(parse_pdf(pdf)):
        # Tender award tables: put each supplier above its own rows before anything else.
        lines, blocks = restructure_awards(act.lines)
        mismatches = 0
        for block in blocks:
            if not block.totals_match:
                mismatches += 1
                logger.warning(
                    "%s p.%d: rows of %s add up to %s, VALOR EMPRESA says %s",
                    act.title, act.page_start, block.name, block.rows_total, block.total,
                )  # fmt: skip
        content = mask_cpf("\n".join(lines))
        chunks = chunk_act(content.splitlines(), embeddings)
        prepared.append(
            PreparedAct(act, mask_cpf(act.title), content, chunks, len(blocks), mismatches)
        )
    return prepared


def ingest_edition(
    conn: psycopg.Connection,
    edition: Edition,
    pdf: Path,
    embeddings: OpenRouterEmbeddings,
) -> dict[str, int]:
    """Store one edition and return counts for the log. The caller owns the transaction."""
    prepared = prepare_acts(pdf, embeddings)
    inputs = [text for p in prepared for text in p.embedding_inputs()]
    vectors = embeddings.embed_array(inputs)

    db.insert_edition(conn, edition, pdf)
    offset = 0
    for p in prepared:
        act_id = db.insert_act(
            conn, edition.cespro_id,
            seq=p.act.seq, section=p.act.section, department=p.act.department,
            act_type=p.act.act_type, title=p.title,
            page_start=p.act.page_start, page_end=p.act.page_end, content=p.content,
        )  # fmt: skip
        n = len(p.chunks)
        db.insert_chunks(
            conn, edition.cespro_id, act_id, p.chunks, vectors[offset : offset + n],
            embeddings.model,
        )  # fmt: skip
        offset += n
    return {
        "acts": len(prepared),
        "chunks": len(inputs),
        "supplier_blocks": sum(p.supplier_blocks for p in prepared),
        "totals_mismatches": sum(p.totals_mismatches for p in prepared),
    }


def run(since: date, until: date, *, force: bool = False) -> int:
    settings = get_settings()
    client = GazetteClient()
    store = GazetteStore(settings.data_dir)
    embeddings = OpenRouterEmbeddings(settings)
    failures = done = skipped = 0

    with db.connect() as conn:
        for edition in client.editions(since, until):
            label = f"{edition.published_on} #{edition.number} ({edition.cespro_id})"
            if db.edition_exists(conn, edition.cespro_id) and not force:
                logger.info("skip %s: already ingested", label)
                skipped += 1
                continue
            started = time.monotonic()
            try:
                pdf = store.pdf_path(edition) if store.has(edition) else store.save(client, edition)
                with conn.transaction():
                    db.delete_edition(conn, edition.cespro_id)
                    stats = ingest_edition(conn, edition, pdf, embeddings)
            except Exception:
                logger.exception("failed %s", label)
                failures += 1
                continue
            done += 1
            logger.info(
                "ingested %s: %d acts, %d chunks, %d supplier blocks (%d totals mismatches) in %.1fs",
                label, stats["acts"], stats["chunks"], stats["supplier_blocks"],
                stats["totals_mismatches"], time.monotonic() - started,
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
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return run(args.since, until, force=args.force)


if __name__ == "__main__":
    raise SystemExit(main())

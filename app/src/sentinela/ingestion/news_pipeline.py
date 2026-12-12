"""Ingest ACidade ON articles: read the feed, store new articles, chunk and embed them.

Known articles (same feed ``guid``) are skipped before any model call, so re-running
costs nothing for stories already stored. Each new article is written in its own
transaction, so one bad item does not stop the run.
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass, field

import psycopg

from sentinela import db, telemetry
from sentinela.config import get_settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.ingestion.chunking import chunk_act
from sentinela.ingestion.news import NewsItem, clean_body, drop_footer, fetch_feed
from sentinela.ingestion.pii import mask_cpf

logger = logging.getLogger(__name__)
SOURCE = "news"


@dataclass
class NewsStats:
    stored: int = 0
    skipped: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)  # (guid, reason)


def ingest_items(conn: psycopg.Connection, items: list[NewsItem], embeddings: OpenRouterEmbeddings) -> NewsStats:
    stats = NewsStats()
    known = db.known_news_guids(conn)
    for item in items:
        if item.guid in known:
            stats.skipped += 1
            telemetry.ingest_news_articles.add(1, {"sentinela.outcome": "skipped"})
            continue
        with telemetry.span("news.article", **{"news.guid": item.guid}) as span:
            try:
                body = clean_body(item.body_html)
                if not body:
                    raise ValueError("article has no text")
                chunks = chunk_act(body.splitlines(), embeddings)
                vectors = embeddings.embed_array(chunks)
                with conn.transaction():
                    article_id = db.insert_news_article(
                        conn,
                        guid=item.guid,
                        url=item.url,
                        title=item.title,
                        published_at=item.published_at,
                        categories=item.categories,
                        body_text=body,
                    )
                    db.insert_news_chunks(conn, article_id, chunks, vectors, embeddings.model)
                stats.stored += 1
                telemetry.ingest_news_articles.add(1, {"sentinela.outcome": "stored"})
            except Exception as error:  # isolate one article from the rest of the run
                reason = f"{type(error).__name__}: {error}"
                logger.warning("news article not stored: %s (%s)", item.guid, reason)
                stats.failed.append((item.guid, reason))
                telemetry.ingest_news_articles.add(1, {"sentinela.outcome": "failed"})
                telemetry.mark_error(span, error)
    return stats


def reclean(conn: psycopg.Connection, embeddings: OpenRouterEmbeddings) -> int:
    """Apply the current footer rules to articles already stored, without downloading.

    Only articles whose text changes get new chunks and embeddings. Returns how many changed.
    """
    changed = 0
    for article_id, body in db.news_bodies(conn):
        new_body = mask_cpf(drop_footer(body))
        if new_body == body:
            continue
        chunks = chunk_act(new_body.splitlines(), embeddings)
        vectors = embeddings.embed_array(chunks)
        with conn.transaction():
            db.replace_news_text(conn, article_id, new_body, chunks, vectors, embeddings.model)
        changed += 1
    logger.info("reclean: %d articles changed", changed)
    return changed


def run(*, url: str | None = None) -> int:
    settings = get_settings()
    started = time.monotonic()
    with telemetry.root_span("ingest.document", **{"sentinela.source": SOURCE, "news.feed_url": url or settings.news_feed_url}) as root:
        try:
            items = fetch_feed(url)
        except Exception as error:
            logger.error("news feed not read, nothing stored: %s", error)
            telemetry.mark_error(root.span, error)
            return 1
        embeddings = OpenRouterEmbeddings(settings)
        with db.connect() as conn:
            stats = ingest_items(conn, items, embeddings)
        root.span.set_attributes({
            "news.stored": stats.stored, "news.skipped": stats.skipped, "news.failed": len(stats.failed),
        })  # fmt: skip
    logger.info(
        "done: %d stored, %d skipped, %d failed, %.1fs",
        stats.stored, stats.skipped, len(stats.failed), time.monotonic() - started,
    )  # fmt: skip
    for guid, reason in stats.failed:
        logger.warning("failed: %s: %s", guid, reason)
    return 1 if stats.failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest ACidade ON news articles into pgvector.")
    parser.add_argument("--url", help="feed URL (default: NEWS_FEED_URL)")
    parser.add_argument("--reclean", action="store_true",
                        help="re-apply the footer rules to stored articles instead of reading the feed")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    for noisy in ("httpx", "httpx2", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    telemetry.setup("ingest")
    try:
        if args.reclean:
            settings = get_settings()
            with db.connect() as conn:
                reclean(conn, OpenRouterEmbeddings(settings))
            return 0
        return run(url=args.url)
    finally:
        telemetry.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())

"""Retrieval: search on chunks (hits), answer on acts (sources).

* ``search`` returns **hits**: chunks ranked by vector similarity, or by vector
  and BM25 keyword search merged with Reciprocal Rank Fusion ("hybrid").
* ``retrieve`` groups those hits into **sources**: one per act. A small act is
  sent whole; a big one as its header plus the matched chunks, so the answer
  model always sees which act (number, object, date) a piece belongs to.
* With reranking on, ``retrieve`` searches more candidate chunks, scores each
  against the question with a rerank model (``rerank``, via OpenRouter), groups
  them by their best score and keeps only the first ``top_n`` acts.
"""

from __future__ import annotations

import logging
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Literal

import psycopg

from sentinela import telemetry
from sentinela.config import get_settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.ingestion.tables import SUPPLIER_PREFIX
from sentinela.rag.keyword import get_index
from sentinela.rag.rerank import Reranker, get_reranker

logger = logging.getLogger(__name__)

Mode = Literal["vector", "hybrid"]

RRF_K = 60  # standard Reciprocal Rank Fusion constant
CANDIDATES = 30  # chunks taken from each search before fusion
WHOLE_ACT_MAX = 3_000  # acts up to this many characters are sent whole
HEADER_MAX = 600  # header length for big acts without supplier blocks
GAP = "[...]"


@dataclass(frozen=True, slots=True)
class Hit:
    """One chunk returned by search."""

    chunk_id: int
    score: float  # cosine similarity (vector) or RRF score (hybrid); higher is better
    act_id: int
    chunk_seq: int
    act_type: str
    title: str
    department: str | None
    published_on: date
    edition: str
    page: int
    content: str

    @property
    def citation(self) -> str:
        """Human-readable reference, e.g. "PORTARIA Nº 1763 — DO 12.518 de 2026-11-10, p. 2"."""
        return f"{self.title} — DO {self.edition} de {self.published_on}, p. {self.page}"


@dataclass(slots=True)
class Source:
    """One act as shown to the answer model, built from one or more hits."""

    act_id: int
    act_type: str
    title: str
    department: str | None
    published_on: date
    edition: str
    page: int
    text: str
    chunk_seqs: list[int] = field(default_factory=list)
    whole_act: bool = False

    @property
    def citation(self) -> str:
        return f"{self.title} — DO {self.edition} de {self.published_on}, p. {self.page}"


_HIT_COLUMNS = """
    c.id, a.id, c.seq, a.act_type, a.title, a.department,
    e.published_on, e.number, a.page_start, c.content
"""

_VECTOR_SQL = f"""
SELECT 1 - (c.embedding <=> %(q)s) AS score, {_HIT_COLUMNS}
FROM gazette_chunks c
JOIN acts a ON a.id = c.act_id
JOIN editions e ON e.cespro_id = c.edition_id
WHERE (%(act_type)s::text IS NULL OR a.act_type = %(act_type)s)
  AND (%(topic)s::text IS NULL OR a.topics @> ARRAY[%(topic)s]::text[])
  AND (%(since)s::date IS NULL OR e.published_on >= %(since)s)
  AND (%(until)s::date IS NULL OR e.published_on <= %(until)s)
ORDER BY c.embedding <=> %(q)s
LIMIT %(k)s
"""

_BY_IDS_SQL = f"""
SELECT {_HIT_COLUMNS}
FROM gazette_chunks c
JOIN acts a ON a.id = c.act_id
JOIN editions e ON e.cespro_id = c.edition_id
WHERE c.id = ANY(%s)
"""


def _hit(row: Sequence, score: float) -> Hit:
    chunk_id, act_id, seq, act_type, title, dept, published_on, edition, page, content = row
    return Hit(chunk_id, score, act_id, seq, act_type, title, dept, published_on, edition, page, content)


def _as_date(value: date | str | None) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) else value


def rrf(*rankings: Sequence[Hashable], k: int = RRF_K) -> list[tuple[Hashable, float]]:
    """Reciprocal Rank Fusion: score(x) = sum over rankings of 1 / (k + rank of x)."""
    scores: dict[Hashable, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


def search(
    conn: psycopg.Connection,
    embeddings: OpenRouterEmbeddings,
    question: str,
    k: int = 8,
    *,
    mode: Mode | None = None,
    act_type: str | None = None,
    topic: str | None = None,
    since: date | str | None = None,
    until: date | str | None = None,
) -> list[Hit]:
    """The ``k`` best chunks for the question, among acts with ``topic`` when given."""
    mode = mode or get_settings().retrieval_mode
    since, until = _as_date(since), _as_date(until)
    query = embeddings.embed_array([question])[0]
    with telemetry.span("sentinela.search.vector") as current:
        vector_rows = conn.execute(
            _VECTOR_SQL,
            {
                "q": query, "k": k if mode == "vector" else CANDIDATES,
                "act_type": act_type, "topic": topic, "since": since, "until": until,
            },
        ).fetchall()  # fmt: skip
        telemetry.set_attributes(current, {
            "sentinela.hits": len(vector_rows),
            "sentinela.top_score": float(vector_rows[0][0]) if vector_rows else None,
        })  # fmt: skip
    if mode == "vector":
        return [_hit(r[1:], float(r[0])) for r in vector_rows]

    with telemetry.span("sentinela.search.bm25") as current:
        index = get_index(conn)
        keyword = index.search(question, CANDIDATES, act_type=act_type, topic=topic, since=since, until=until)
        telemetry.set_attributes(current, {
            "sentinela.hits": len(keyword),
            "sentinela.bm25.index_chunks": len(index.docs),
            "sentinela.bm25.index_build_s": index.build_seconds,
        })  # fmt: skip
    with telemetry.span("sentinela.search.fuse") as current:
        fused = rrf([r[1] for r in vector_rows], [chunk_id for chunk_id, _ in keyword])[:k]
        rows = {r[0]: r for r in conn.execute(_BY_IDS_SQL, ([cid for cid, _ in fused],)).fetchall()}
        hits = [_hit(rows[cid], score) for cid, score in fused if cid in rows]
        telemetry.set_attributes(current, {
            "sentinela.hits": len(hits), "sentinela.chunk_ids": [h.chunk_id for h in hits],
        })  # fmt: skip
    return hits


def act_header(content: str) -> str:
    """Opening of an act: everything before the first supplier block, or its first lines."""
    lines = content.splitlines()
    if any(line.startswith(SUPPLIER_PREFIX) for line in lines):
        head = lines[: next(i for i, line in enumerate(lines) if line.startswith(SUPPLIER_PREFIX))]
        return "\n".join(head)
    header: list[str] = []
    for line in lines:
        if header and len("\n".join([*header, line])) > HEADER_MAX:
            break
        header.append(line)
    return "\n".join(header)


def supplier_summary(act_content: str) -> str | None:
    """All supplier lines of an award act, so a partial view still names every winner."""
    lines = [line for line in act_content.splitlines() if line.startswith(SUPPLIER_PREFIX)]
    if not lines:
        return None
    return "\n".join(["Fornecedores adjudicados neste ato (lista completa):", *lines])


def build_source_text(
    act_content: str, chunks: dict[int, str], n_chunks: int | None = None
) -> tuple[str, bool]:
    """Text for one act: whole when small; otherwise header, supplier list (award acts)
    and the matched chunks, with ``[...]`` wherever part of the act is left out."""
    if len(act_content) <= WHOLE_ACT_MAX:
        return act_content, True
    parts: list[str] = []
    if 0 not in chunks:  # chunk 0 already starts with the header
        parts.append(act_header(act_content))
    if summary := supplier_summary(act_content):
        parts.append(summary)
    if 0 not in chunks:
        parts.append(GAP)  # the matched chunks start later in the act
    previous: int | None = None
    for seq in sorted(chunks):
        if previous is not None and seq != previous + 1:
            parts.append(GAP)
        parts.append(chunks[seq])
        previous = seq
    if n_chunks is not None and previous is not None and previous < n_chunks - 1:
        parts.append(GAP)  # the act continues after the last chunk shown
    return "\n".join(parts), False


def group_by_act(conn: psycopg.Connection, hits: list[Hit]) -> list[Source]:
    """One source per act, ordered by each act's best hit."""
    by_act: dict[int, list[Hit]] = {}
    for hit in hits:
        by_act.setdefault(hit.act_id, []).append(hit)
    if not by_act:
        return []
    rows = conn.execute(
        """
        SELECT a.id, a.content, (SELECT count(*) FROM gazette_chunks c WHERE c.act_id = a.id)
        FROM acts a WHERE a.id = ANY(%s)
        """,
        (list(by_act),),
    ).fetchall()
    contents = {r[0]: r[1] for r in rows}
    n_chunks = {r[0]: int(r[2]) for r in rows}

    sources = []
    for act_id, act_hits in by_act.items():  # dicts keep insertion order = best hit first
        first = act_hits[0]
        text, whole = build_source_text(
            contents[act_id], {h.chunk_seq: h.content for h in act_hits}, n_chunks[act_id]
        )
        sources.append(
            Source(
                act_id=act_id, act_type=first.act_type, title=first.title,
                department=first.department, published_on=first.published_on,
                edition=first.edition, page=first.page, text=text,
                chunk_seqs=sorted(h.chunk_seq for h in act_hits), whole_act=whole,
            )
        )  # fmt: skip
    return sources


def rerank_hits(reranker: Reranker, question: str, hits: list[Hit]) -> list[Hit]:
    """Hits sorted by the reranker's score (stored as ``score``), best first.

    Chunks after an act's first lose its title, so it is put back for scoring.
    """
    texts = [h.content if h.content.startswith(h.title) else f"{h.title}\n{h.content}" for h in hits]
    scores = reranker.score(question, texts)
    ranked = sorted(zip(hits, scores, strict=True), key=lambda pair: pair[1], reverse=True)
    return [replace(hit, score=score) for hit, score in ranked]


def _rerank(
    reranker: Reranker | None, model: str, question: str, hits: list[Hit], conn: psycopg.Connection,
    top_n: int,
) -> list[Source]:
    """Rerank, group by act and cut to ``top_n``; on any failure keep the search order."""
    with telemetry.span(
        "sentinela.rerank", **{"sentinela.rerank.model": model, "sentinela.rerank.candidates": len(hits)}
    ) as current:  # fmt: skip
        ordered = hits
        if hits:
            try:
                if reranker is None:
                    raise RuntimeError(f"reranker {model} is not available")
                ordered = rerank_hits(reranker, question, hits)
            except Exception as error:
                logger.warning("reranking failed, using the search order: %s", error)
                telemetry.mark_error(current, error)
        sources = group_by_act(conn, ordered)
        kept = sources[:top_n]
        telemetry.set_attributes(current, {
            "sentinela.rerank.acts_before": len(sources), "sentinela.rerank.acts_kept": len(kept),
        })  # fmt: skip
    return kept


def retrieve(
    conn: psycopg.Connection,
    embeddings: OpenRouterEmbeddings,
    question: str,
    k: int | None = None,
    *,
    mode: Mode | None = None,
    act_type: str | None = None,
    topic: str | None = None,
    since: date | str | None = None,
    until: date | str | None = None,
    rerank: bool | None = None,
    top_n: int | None = None,
    reranker: Reranker | None = None,
) -> list[Source]:
    """Search ``k`` chunks and group them into act sources for the answer model.

    With reranking on (``rerank`` or ``RERANK_ENABLED``), search ``rerank_candidates``
    chunks instead, rerank them and keep the best ``top_n`` acts. ``reranker`` is
    for tests; by default the configured OpenRouter rerank model is used.
    """
    settings = get_settings()
    k = k or settings.retrieval_k
    mode = mode or settings.retrieval_mode
    rerank = settings.rerank_enabled if rerank is None else rerank
    top_n = top_n or settings.rerank_top_n
    with telemetry.span(
        "sentinela.retrieve", **{"sentinela.mode": mode, "sentinela.k": k, "sentinela.filter.act_type": act_type,
                           "sentinela.filter.topic": topic,
                           "sentinela.filter.since": since, "sentinela.filter.until": until,
                           "sentinela.rerank.enabled": rerank, "sentinela.rerank.top_n": top_n if rerank else None}
    ):  # fmt: skip
        n_hits = settings.rerank_candidates if rerank else k
        hits = search(
            conn, embeddings, question, n_hits, mode=mode, act_type=act_type, topic=topic,
            since=since, until=until,
        )
        if rerank:
            model = settings.rerank_model
            if reranker is None and hits:
                reranker = get_reranker(model)
            sources = _rerank(reranker, model, question, hits, conn, top_n)
        else:
            with telemetry.span("sentinela.group_sources") as current:
                sources = group_by_act(conn, hits)
                telemetry.set_attributes(current, {
                    "sentinela.sources": len(sources),
                    "sentinela.act_ids": [s.act_id for s in sources],
                    "sentinela.whole_acts": sum(s.whole_act for s in sources),
                    "sentinela.chars_sent": sum(len(s.text) for s in sources),
                })  # fmt: skip
    return sources

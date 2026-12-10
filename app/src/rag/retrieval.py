"""Find the chunks most similar to a question (vector search only, for now)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import psycopg

from rag.embeddings import OpenRouterEmbeddings


@dataclass(frozen=True, slots=True)
class Hit:
    score: float  # cosine similarity, higher is closer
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


_SEARCH_SQL = """
SELECT 1 - (c.embedding <=> %(q)s) AS score,
       a.id, c.seq, a.act_type, a.title, a.department,
       e.published_on, e.number, a.page_start, c.content
FROM chunks c
JOIN acts a ON a.id = c.act_id
JOIN editions e ON e.cespro_id = c.edition_id
WHERE (%(act_type)s::text IS NULL OR a.act_type = %(act_type)s)
  AND (%(since)s::date IS NULL OR e.published_on >= %(since)s)
  AND (%(until)s::date IS NULL OR e.published_on <= %(until)s)
ORDER BY c.embedding <=> %(q)s
LIMIT %(k)s
"""


def search(
    conn: psycopg.Connection,
    embeddings: OpenRouterEmbeddings,
    question: str,
    k: int = 5,
    *,
    act_type: str | None = None,
    since: date | str | None = None,
    until: date | str | None = None,
) -> list[Hit]:
    query = embeddings.embed_array([question])[0]
    rows = conn.execute(
        _SEARCH_SQL,
        {"q": query, "k": k, "act_type": act_type, "since": since, "until": until},
    ).fetchall()
    return [Hit(float(r[0]), *r[1:]) for r in rows]

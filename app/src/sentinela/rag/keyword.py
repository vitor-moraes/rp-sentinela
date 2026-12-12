"""BM25 keyword search over the chunks, in memory.

Vector search finds text with the same meaning; this finds text with the same
words. BM25 weights rare terms (a CNPJ, "0211/2026", a supplier's name) above
common ones ("municipal", "prefeitura") and corrects for chunk length.

The index is built from Postgres the first time it is used in a process and
rebuilt when the chunks table changes (new ingest). It holds every chunk's
tokens in memory: fine for months of gazettes; revisit if it gets slow.
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date

import psycopg
import snowballstemmer
from rank_bm25 import BM25Okapi

logger = logging.getLogger(__name__)

_STEMMER = snowballstemmer.stemmer("portuguese")

# Numbers and IDs with inner punctuation stay whole: 0211/2026, 41.992.588/0001-94, 2.525.727,30
_TOKEN = re.compile(r"\d+(?:[./,-]\d+)*|[^\W\d_]+", re.UNICODE)
# People often type Portuguese without accents; put the usual endings back before stemming.
_ACCENT_SUFFIXES = (("coes", "ções"), ("cao", "ção"), ("oes", "ões"), ("aes", "ães"), ("ao", "ão"))

STOP_WORDS = frozenset(
    """a ao aos aquela aquelas aquele aqueles aquilo as até com como da das de dela delas dele deles
    depois do dos e ela elas ele eles em entre era eram essa essas esse esses esta estas este estes
    eu foi foram há isso isto já lhe lhes mais mas me mesmo meu minha muito na nas nem no nos nossa
    nosso num numa o os ou para pela pelas pelo pelos por qual quando que quem se seja sem ser seu
    seus só sua suas também te tem têm tu tua um uma você vocês vos""".split()
)


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _stem(word: str) -> str:
    for plain, accented in _ACCENT_SUFFIXES:
        if word.endswith(plain):
            word = word[: -len(plain)] + accented
            break
    return _strip_accents(_STEMMER.stemWord(word))


def tokenize(text: str) -> list[str]:
    """Lower-case, stem and de-accent words; keep IDs whole and also as bare digits."""
    tokens: list[str] = []
    for raw in _TOKEN.findall(text.lower()):
        if raw[0].isdigit():
            tokens.append(raw)
            digits = re.sub(r"\D", "", raw)
            if digits != raw and len(digits) >= 4:
                tokens.append(digits)
        elif raw not in STOP_WORDS and len(raw) > 1:
            tokens.append(_stem(raw))
    return tokens


@dataclass(frozen=True, slots=True)
class _Doc:
    chunk_id: int
    act_type: str
    published_on: date
    topics: frozenset[str] = frozenset()


class KeywordIndex:
    def __init__(self, docs: list[_Doc], tokens: list[list[str]], fingerprint: tuple) -> None:
        self.docs = docs
        self.fingerprint = fingerprint
        self._terms = [frozenset(doc_tokens) for doc_tokens in tokens]
        self._bm25 = BM25Okapi(tokens) if tokens else None
        self.build_seconds: float | None = None  # set by ``build``; None when reused from cache

    @classmethod
    def build(cls, conn: psycopg.Connection) -> KeywordIndex:
        started = time.monotonic()
        rows = conn.execute(
            """
            SELECT c.id, c.content, a.act_type, e.published_on, a.topics
            FROM gazette_chunks c
            JOIN acts a ON a.id = c.act_id
            JOIN editions e ON e.cespro_id = c.edition_id
            ORDER BY c.id
            """
        ).fetchall()
        docs = [_Doc(r[0], r[2], r[3], frozenset(r[4] or ())) for r in rows]
        index = cls(docs, [tokenize(r[1]) for r in rows], _fingerprint(conn))
        index.build_seconds = round(time.monotonic() - started, 3)
        logger.info("BM25 index: %d chunks in %.2fs", len(docs), index.build_seconds)
        return index

    def search(
        self,
        question: str,
        k: int = 30,
        *,
        act_type: str | None = None,
        topic: str | None = None,
        since: date | None = None,
        until: date | None = None,
    ) -> list[tuple[int, float]]:
        """Best ``k`` chunk ids with their BM25 score, among chunks sharing a term with the question.

        Matching is decided by shared terms, not by score: BM25's IDF can be zero or
        negative for a term found in most chunks, which would hide real matches.
        """
        query = tokenize(question)
        if self._bm25 is None or not query:
            return []
        scores = self._bm25.get_scores(query)
        wanted = set(query)
        matching = [i for i, terms in enumerate(self._terms) if terms & wanted]
        results: list[tuple[int, float]] = []
        for i in sorted(matching, key=lambda i: scores[i], reverse=True):
            if len(results) == k:
                break
            doc = self.docs[i]
            if act_type and doc.act_type != act_type:
                continue
            if topic and topic not in doc.topics:
                continue
            if (since and doc.published_on < since) or (until and doc.published_on > until):
                continue
            results.append((doc.chunk_id, float(scores[i])))
        return results


def _fingerprint(conn: psycopg.Connection) -> tuple:
    row = conn.execute("SELECT count(*), coalesce(max(id), 0) FROM gazette_chunks").fetchone()
    return tuple(row) if row else (0, 0)


_cache: KeywordIndex | None = None


def get_index(conn: psycopg.Connection) -> KeywordIndex:
    """The cached index, rebuilt when the chunks table has changed."""
    global _cache
    if _cache is None or _cache.fingerprint != _fingerprint(conn):
        _cache = KeywordIndex.build(conn)
    else:
        _cache.build_seconds = None  # reused: no build in this call
    return _cache

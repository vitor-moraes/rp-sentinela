"""Split an act's text into chunks for retrieval.

* Short acts (most portarias and extratos) stay whole.
* Table-heavy acts (tender awards) are packed line by line, so table rows and
  the supplier lines under them stay together.
* Other long acts get semantic chunking: embed each sentence together with its
  neighbours, and start a new chunk where the distance between consecutive
  sentences is in the top ``100 - breakpoint_percentile`` percent, i.e. where
  the topic changes. Tiny chunks are merged and oversized ones are split.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag.embeddings import OpenRouterEmbeddings


@dataclass(frozen=True, slots=True)
class ChunkingConfig:
    max_single_chunk: int = 1_500  # acts up to this size are not split
    min_chunk: int = 300
    max_chunk: int = 4_000
    breakpoint_percentile: float = 90.0
    table_line_ratio: float = 0.3  # share of " | " rows that marks an act as a table
    wrapped_line_min: int = 110  # shorter lines end a paragraph or a list item


DEFAULT_CONFIG = ChunkingConfig()

_TABLE_ROW = " | "
_SENTENCE_END = re.compile(r"(?<=[.;!?])\s+(?=[\"“(A-ZÀ-Ý0-9])")
# Words after which a "." does not end a sentence.
_ABBREVIATIONS = re.compile(
    r"(?:\b(?:Art|Arts|art|arts|n|nº|Nº|Sr|Sra|Srs|Dr|Dra|Prof|Inc|inc|Ltda|LTDA|"
    r"S\.A|p|pág|fls|Proc|Av|R|Cia|ME|EPP|C\.P\.F|R\.G)\.|\b[a-zA-Z]\.)$"
    r"|^\(?\d{1,3}[.)]$"  # a list marker on its own: "1." or "(2)"
)


def _paragraphs(lines: list[str], wrapped_line_min: int) -> list[str]:
    """Re-join lines that the PDF wrapped in the middle of a paragraph."""
    paragraphs: list[str] = []
    buffer: list[str] = []
    for line in lines:
        buffer.append(line.strip())
        if len(line) < wrapped_line_min or line.rstrip().endswith((".", ";", ":")):
            paragraphs.append(" ".join(buffer))
            buffer = []
    if buffer:
        paragraphs.append(" ".join(buffer))
    return [p for p in paragraphs if p]


def split_sentences(paragraph: str) -> list[str]:
    pieces = _SENTENCE_END.split(paragraph)
    sentences: list[str] = []
    for piece in pieces:
        if sentences and _ABBREVIATIONS.search(sentences[-1]):
            sentences[-1] = f"{sentences[-1]} {piece}"
        else:
            sentences.append(piece)
    return [s.strip() for s in sentences if s.strip()]


def _hard_split(text: str, max_chunk: int) -> list[str]:
    if len(text) <= max_chunk:
        return [text]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chunk, chunk_overlap=0, separators=["\n", ". ", "; ", ", ", " ", ""]
    )
    return splitter.split_text(text)


def _pack_lines(lines: list[str], max_chunk: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in lines:
        if current and size + len(line) + 1 > max_chunk:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return [piece for chunk in chunks for piece in _hard_split(chunk, max_chunk)]


def breakpoints(vectors: np.ndarray, percentile: float) -> list[int]:
    """Indexes ``i`` after which a new chunk starts (between sentence i and i+1)."""
    if len(vectors) < 2:
        return []
    distances = 1.0 - np.sum(vectors[:-1] * vectors[1:], axis=1)  # vectors are unit length
    threshold = np.percentile(distances, percentile)
    return [i for i, d in enumerate(distances) if d > threshold]


def _merge_small(groups: list[str], min_chunk: int, max_chunk: int) -> list[str]:
    """Glue chunks under ``min_chunk`` (a lone title, a signature) to a neighbour.

    The merged chunk may go over ``max_chunk`` by up to ``min_chunk``.
    """
    merged: list[str] = []
    for group in groups:
        if merged and (len(merged[-1]) < min_chunk or len(group) < min_chunk) and (
            len(merged[-1]) + len(group) + 1 <= max_chunk + min_chunk
        ):
            merged[-1] = f"{merged[-1]}\n{group}"
        else:
            merged.append(group)
    return merged


def semantic_chunks(
    lines: list[str], embeddings: OpenRouterEmbeddings, config: ChunkingConfig = DEFAULT_CONFIG
) -> list[str]:
    units: list[tuple[int, str]] = [
        (p_index, sentence)
        for p_index, paragraph in enumerate(_paragraphs(lines, config.wrapped_line_min))
        for sentence in split_sentences(paragraph)
    ]
    if len(units) < 3:
        return _hard_split("\n".join(s for _, s in units), config.max_chunk)

    sentences = [s for _, s in units]
    # Each sentence is embedded with its neighbours, which smooths out short sentences.
    windows = [" ".join(sentences[max(0, i - 1) : i + 2]) for i in range(len(sentences))]
    cuts = set(breakpoints(embeddings.embed_array(windows), config.breakpoint_percentile))

    groups: list[str] = []
    current = ""
    for i, (p_index, sentence) in enumerate(units):
        if current:
            same_paragraph = units[i - 1][0] == p_index
            current += (" " if same_paragraph else "\n") + sentence
        else:
            current = sentence
        if i in cuts:
            groups.append(current)
            current = ""
    if current:
        groups.append(current)

    pieces = [piece for group in groups for piece in _hard_split(group, config.max_chunk)]
    return _merge_small(pieces, config.min_chunk, config.max_chunk)


def chunk_act(
    lines: list[str], embeddings: OpenRouterEmbeddings, config: ChunkingConfig = DEFAULT_CONFIG
) -> list[str]:
    """Chunks for one act, given its (already masked) lines."""
    text = "\n".join(lines)
    if len(text) <= config.max_single_chunk:
        return [text]
    table_rows = sum(_TABLE_ROW in line for line in lines)
    if table_rows / len(lines) >= config.table_line_ratio:
        size = config.max_chunk // 2
        return _merge_small(_pack_lines(lines, size), config.min_chunk, size)
    return semantic_chunks(lines, embeddings, config)

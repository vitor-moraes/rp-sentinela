"""Embeddings through OpenRouter, shortened to ``embedding_dim`` values.

Qwen3-Embedding is trained so that the first N values of a vector are a
usable embedding on their own (Matryoshka representation learning). We keep
the first ``embedding_dim`` values and re-normalise them, which keeps
cosine similarity meaningful and lets pgvector index the column with HNSW.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from langchain_core.embeddings import Embeddings
from langchain_openai import OpenAIEmbeddings

from rag.config import Settings, get_settings


def truncate_normalize(vectors: Sequence[Sequence[float]], dim: int) -> np.ndarray:
    """Keep the first ``dim`` values of each vector and scale each row to unit length."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[1] < dim:
        raise ValueError(f"expected vectors with at least {dim} values, got shape {arr.shape}")
    arr = arr[:, :dim]
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


class OpenRouterEmbeddings(Embeddings):
    """LangChain ``Embeddings`` that returns unit-length vectors of ``embedding_dim`` values."""

    def __init__(self, settings: Settings | None = None, inner: Embeddings | None = None) -> None:
        settings = settings or get_settings()
        self.model = settings.embedding_model
        self.dim = settings.embedding_dim
        if inner is None:
            if settings.openrouter_api_key is None:
                raise RuntimeError("OPENROUTER_API_KEY is not set (see .env.example)")
            inner = OpenAIEmbeddings(
                model=settings.embedding_model,
                base_url=settings.openrouter_base_url,
                api_key=settings.openrouter_api_key,
                # Send raw strings. With the check on, LangChain sends OpenAI tiktoken
                # token ids, which models from other providers do not understand.
                check_embedding_ctx_length=False,
                chunk_size=settings.embedding_batch_size,
                max_retries=5,
            )
        self._inner = inner

    def embed_array(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dim), dtype=np.float32)
        return truncate_normalize(self._inner.embed_documents(texts), self.dim)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.embed_array(texts).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_array([text])[0].tolist()

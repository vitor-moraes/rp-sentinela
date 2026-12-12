"""Embeddings through OpenRouter, shortened to ``embedding_dim`` values.

Qwen3-Embedding is trained so that the first N values of a vector are a
usable embedding on their own (Matryoshka representation learning). We keep
the first ``embedding_dim`` values and re-normalise them, which keeps
cosine similarity meaningful and lets pgvector index the column with HNSW.
"""

from __future__ import annotations

import time
from collections.abc import Sequence

import numpy as np
import openai
from langchain_core.embeddings import Embeddings

from sentinela import telemetry
from sentinela.config import Settings, get_settings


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
    """LangChain ``Embeddings`` that returns unit-length vectors of ``embedding_dim`` values.

    Calls the OpenAI-compatible endpoint directly (not LangChain's ``OpenAIEmbeddings``)
    because only the raw response carries OpenRouter's ``usage.cost``. Each batch is one
    ``embeddings {model}`` span with its tokens and cost.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        inner: Embeddings | None = None,
        client: openai.OpenAI | None = None,
    ) -> None:
        settings = settings or get_settings()
        self.model = settings.embedding_model
        self.dim = settings.embedding_dim
        self.batch_size = settings.embedding_batch_size
        self._inner = inner  # a fake for tests; no usage or cost
        if inner is None and client is None:
            if settings.openrouter_api_key is None:
                raise RuntimeError("OPENROUTER_API_KEY is not set (see .env.example)")
            client = openai.OpenAI(
                base_url=settings.openrouter_base_url,
                api_key=settings.openrouter_api_key.get_secret_value(),
                max_retries=5,
            )
        self._client = client

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        with telemetry.span(
            f"embeddings {self.model}", **{"sentinela.inputs": len(texts)}
        ) as current:
            started = time.monotonic()
            if self._inner is not None:
                vectors = self._inner.embed_documents(texts)
                tokens = cost = None
            else:
                assert self._client is not None
                response = self._client.embeddings.create(
                    model=self.model, input=texts, encoding_format="float"
                )
                if not response.data or len(response.data) != len(texts):
                    raise RuntimeError(
                        f"embeddings: expected {len(texts)} vectors, got {len(response.data or [])}"
                    )
                vectors = [d.embedding for d in sorted(response.data, key=lambda d: d.index)]
                usage = response.usage
                tokens = getattr(usage, "prompt_tokens", None)
                raw_cost = getattr(usage, "cost", None)
                cost = float(raw_cost) if raw_cost is not None else None
            telemetry.record_model_call(
                current,
                operation="embeddings",
                model=self.model,
                duration_s=time.monotonic() - started,
                input_tokens=tokens,
                cost_usd=cost,
            )
            return vectors

    def embed_array(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dim), dtype=np.float32)
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            vectors.extend(self._embed_batch(texts[i : i + self.batch_size]))
        return truncate_normalize(vectors, self.dim)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.embed_array(texts).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_array([text])[0].tolist()

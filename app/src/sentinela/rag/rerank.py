"""Rerank candidate chunks with a rerank model served by OpenRouter.

``POST {OPENROUTER_BASE_URL}/rerank`` takes the question and the chunk texts and
returns one relevance score per text. Each call is traced like the other model
calls, so its cost adds up in the question's trace and in the evaluation.

``get_reranker`` returns ``None`` when no API key is set, so retrieval can fall
back to the search order instead of failing the question.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from typing import Any, Protocol

import requests

from sentinela import telemetry
from sentinela.config import get_settings

logger = logging.getLogger(__name__)

TIMEOUT_S = 30


class Reranker(Protocol):
    model: str

    def score(self, question: str, texts: Sequence[str]) -> list[float]:
        """One relevance score per text; higher is more relevant."""
        ...


class OpenRouterReranker:
    def __init__(self, model: str, api_key: str, base_url: str, session: Any = None) -> None:
        self.model = model
        self._url = f"{base_url.rstrip('/')}/rerank"
        self._session = session or requests.Session()
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    def score(self, question: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        started = time.monotonic()
        with telemetry.span(f"rerank {self.model}") as current:
            response = self._session.post(
                self._url, headers=self._headers, timeout=TIMEOUT_S,
                json={"model": self.model, "query": question, "documents": list(texts)},
            )  # fmt: skip
            response.raise_for_status()
            body = response.json()
            scores: list[float | None] = [None] * len(texts)
            for result in body.get("results", []):
                scores[result["index"]] = float(result["relevance_score"])
            if any(s is None for s in scores):
                raise ValueError(f"rerank returned {len(body.get('results', []))} scores for {len(texts)} texts")
            usage = body.get("usage") or {}
            telemetry.record_model_call(
                current, operation="rerank", model=self.model,
                duration_s=time.monotonic() - started, cost_usd=usage.get("cost"),
                response_model=body.get("model"),
            )  # fmt: skip
        return [float(s) for s in scores]


def _load(model: str) -> OpenRouterReranker:
    settings = get_settings()
    if settings.openrouter_api_key is None:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    return OpenRouterReranker(
        model, settings.openrouter_api_key.get_secret_value(), settings.openrouter_base_url
    )


def get_reranker(model: str) -> Reranker | None:
    """A reranker for ``model``, or ``None`` (logged) if it cannot be set up."""
    try:
        return _load(model)
    except Exception:
        logger.warning("reranker %s could not be set up; using the search order", model, exc_info=True)
        return None

"""Chat models through OpenRouter, traced with OpenTelemetry."""

from __future__ import annotations

import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from langchain_openai import ChatOpenAI
from opentelemetry import trace
from opentelemetry.trace import Span

from sentinela import telemetry
from sentinela.config import get_settings


def usage_cost(llm_output: dict[str, Any] | None) -> float | None:
    """OpenRouter's cost in USD for one call, from the raw ``usage`` it returns."""
    usage = (llm_output or {}).get("token_usage") or {}
    cost = usage.get("cost")
    return float(cost) if cost is not None else None


class TelemetryCallback(BaseCallbackHandler):
    """One ``chat {model}`` span per call, with tokens, cost and the GenAI attributes.

    Set on the model itself, so it also runs for ``with_structured_output`` (the judge).
    """

    def __init__(self, model: str) -> None:
        self.model = model
        self._open: dict[UUID, tuple[Span, float]] = {}

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list, *, run_id: UUID, **kwargs: Any
    ) -> None:
        span = telemetry.tracer.start_span(
            f"chat {self.model}", kind=trace.SpanKind.CLIENT
        )  # parent: the span current in this thread
        self._open[run_id] = (span, time.monotonic())

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        opened = self._open.pop(run_id, None)
        if opened is None:
            return
        span, started = opened
        usage = ((response.llm_output or {}).get("token_usage")) or {}
        info = (response.generations[0][0].generation_info or {}) if response.generations else {}
        telemetry.record_model_call(
            span,
            operation="chat",
            model=self.model,
            duration_s=time.monotonic() - started,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cost_usd=usage_cost(response.llm_output),
            response_model=(response.llm_output or {}).get("model_name"),
            finish_reason=info.get("finish_reason"),
        )
        span.end()

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        opened = self._open.pop(run_id, None)
        if opened is None:
            return
        span, _ = opened
        telemetry.mark_error(span, error)
        span.set_attribute("gen_ai.error.detail", error_detail(error))
        span.end()


def error_detail(error: BaseException) -> str:
    """The error, with the provider's own message when OpenRouter wraps it as "Provider returned error"."""
    text = f"{type(error).__name__}: {error}"
    body = getattr(error, "body", None)
    metadata = body.get("metadata") if isinstance(body, dict) else None
    if isinstance(metadata, dict) and metadata.get("raw"):
        text += f" [{metadata.get('provider_name', 'provider')}: {str(metadata['raw'])[:300]}]"
    return text


def chat(model: str, temperature: float = 0.0) -> ChatOpenAI:
    settings = get_settings()
    if settings.openrouter_api_key is None:
        raise RuntimeError("OPENROUTER_API_KEY is not set (see .env.example)")
    return ChatOpenAI(
        model=model,
        base_url=settings.openrouter_base_url,
        api_key=settings.openrouter_api_key,
        temperature=temperature,
        max_retries=3,
        timeout=120,
        callbacks=[TelemetryCallback(model)],
    )

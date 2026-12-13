"""OpenTelemetry: traces, metrics and logs, sent over OTLP/HTTP (see docs/observability.md).

Nothing here knows about a particular source. A flow opens a ``root_span`` (one
question, one evaluation question, one ingested document); steps inside it open
``span``s; model calls report through ``record_model_call``, which also adds
their cost to the root span so it carries the total.

Until ``setup`` runs, or when telemetry is disabled or the collector cannot be
reached, the OpenTelemetry API is a no-op: spans are not recorded and the code
around them works the same.
"""

from __future__ import annotations

import contextvars
import logging
import socket
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urlparse

from opentelemetry import metrics, trace
from opentelemetry.trace import Span, Status, StatusCode

from sentinela.config import get_settings

logger = logging.getLogger(__name__)

tracer = trace.get_tracer("sentinela")
meter = metrics.get_meter("sentinela")

# Bucket boundaries sized for this project (the defaults suit milliseconds, not USD or seconds).
SECONDS = [0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 20, 30, 60, 120, 300, 600, 1200]
USD = [0.00001, 0.0001, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.25, 1]
TOKENS = [10, 50, 100, 500, 1_000, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000]
SCORES = [0.1, 0.25, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0]

# Instruments made from the API meter start working once ``setup`` installs a provider.
_op_duration = meter.create_histogram(
    "gen_ai.client.operation.duration", unit="s", description="Duration of model calls",
    explicit_bucket_boundaries_advisory=SECONDS,
)
_token_usage = meter.create_histogram(
    "gen_ai.client.token.usage", unit="{token}", description="Tokens per model call",
    explicit_bucket_boundaries_advisory=TOKENS,
)
_llm_cost = meter.create_counter("sentinela.llm.cost", unit="USD", description="Cost of model calls")
gateway_calls = meter.create_counter(
    "sentinela.gateway.calls", unit="{call}", description="MCP calls through the gateway, by server and outcome"
)
gateway_flags = meter.create_counter(
    "sentinela.gateway.flags", unit="{flag}", description="Instruction-like phrases flagged in tool output, by server"
)
question_duration = meter.create_histogram(
    "sentinela.question.duration", unit="s", description="Time to answer one question",
    explicit_bucket_boundaries_advisory=SECONDS,
)
question_cost = meter.create_histogram(
    "sentinela.question.cost", unit="USD", description="Model cost of one question",
    explicit_bucket_boundaries_advisory=USD,
)
eval_score = meter.create_histogram(
    "sentinela.eval.score", description="RAG triad scores", explicit_bucket_boundaries_advisory=SCORES
)
ingest_documents = meter.create_counter(
    "sentinela.ingest.documents", unit="{document}", description="Documents by ingestion status"
)
ingest_chunks = meter.create_counter("sentinela.ingest.chunks", unit="{chunk}", description="Chunks stored")
ingest_news_articles = meter.create_counter(
    "sentinela.ingest.news_articles", unit="{article}", description="News articles by outcome"
)
ingest_award_acts = meter.create_counter(
    "sentinela.ingest.award_acts", unit="{act}",
    description="Acts with an award table header, by outcome (parsed or failed)",
)
ingest_awards = meter.create_counter("sentinela.ingest.awards", unit="{award}", description="Awards stored")
ingest_topics = meter.create_counter(
    "sentinela.ingest.topics", unit="{item}", description="Acts and articles per topic (none = no topic), by source"
)
ingest_classified = meter.create_counter(
    "sentinela.ingest.classified", unit="{item}", description="Acts and articles classified, by source and outcome (classified or failed)"
)
ingest_duration = meter.create_histogram(
    "sentinela.ingest.duration", unit="s", description="Time to ingest one document",
    explicit_bucket_boundaries_advisory=SECONDS,
)

_providers: list[Any] = []  # what setup installed, for shutdown
_entrypoint = "unknown"  # metric label: which command made the call (ask, eval, ingest, ...)


# --- setup ------------------------------------------------------------------


def _reachable(endpoint: str, timeout: float = 0.5) -> bool:
    url = urlparse(endpoint)
    try:
        with socket.create_connection((url.hostname or "localhost", url.port or 4318), timeout):
            return True
    except OSError:
        return False


def setup(entrypoint: str) -> bool:
    """Send telemetry to the OTLP endpoint. Returns whether it is on.

    Call once per process, from the entry point (``ask``, ``eval``, ``ingest``, ``notebook``).
    """
    settings = get_settings()
    if _providers:
        return True
    if not settings.telemetry_enabled:
        return False
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
    if not _reachable(endpoint):
        logger.warning("telemetry off: no collector at %s (run `make up`)", endpoint)
        return False

    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    configure(
        entrypoint,
        span_processor=BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces")),
        metric_reader=PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics"), export_interval_millis=5_000
        ),
    )
    logs = LoggerProvider(resource=_resource(entrypoint))
    logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{endpoint}/v1/logs")))
    logging.getLogger().addHandler(OtelLogHandler(logs))
    _providers.append(logs)
    return True


def _resource(entrypoint: str):  # noqa: ANN202 - SDK type imported lazily
    from opentelemetry.sdk.resources import Resource

    settings = get_settings()
    return Resource.create(
        {"service.name": settings.otel_service_name or settings.project_name, "sentinela.entrypoint": entrypoint}
    )


def configure(entrypoint: str, *, span_processor: Any, metric_reader: Any) -> None:
    """Install tracer and meter providers. ``setup`` uses OTLP; tests use in-memory ones.

    Every trace is kept (AlwaysOn). Tail sampling, when needed, goes in the collector.
    """
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.sampling import ALWAYS_ON

    global _entrypoint
    _entrypoint = entrypoint
    resource = _resource(entrypoint)
    tracer_provider = TracerProvider(resource=resource, sampler=ALWAYS_ON)
    tracer_provider.add_span_processor(span_processor)
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(meter_provider)
    _providers.extend([tracer_provider, meter_provider])


def shutdown() -> None:
    """Flush and stop everything; call before the process exits so short runs keep their data."""
    for provider in reversed(_providers):
        try:
            provider.shutdown()
        except Exception:  # noqa: BLE001 - telemetry must never break the command
            logger.debug("telemetry shutdown failed", exc_info=True)
    _providers.clear()


class OtelLogHandler(logging.Handler):
    """Sends ``logging`` records to the OTLP log pipeline (Loki), with the current trace
    and span ids, so Grafana can jump from a trace to its logs and back."""

    def __init__(self, provider: Any, level: int = logging.INFO) -> None:
        super().__init__(level)
        self._provider = provider

    def emit(self, record: logging.LogRecord) -> None:
        from opentelemetry.logs import SeverityNumber

        if record.name.startswith("opentelemetry"):
            return  # the exporters' own logs would loop back here
        severity = {
            logging.DEBUG: SeverityNumber.DEBUG, logging.INFO: SeverityNumber.INFO,
            logging.WARNING: SeverityNumber.WARN, logging.ERROR: SeverityNumber.ERROR,
            logging.CRITICAL: SeverityNumber.FATAL,
        }.get(record.levelno, SeverityNumber.INFO)  # fmt: skip
        try:
            self._provider.get_logger(record.name).emit(
                timestamp=int(record.created * 1e9),
                severity_number=severity,
                severity_text=record.levelname,
                body=record.getMessage(),
                attributes={"code.function": record.funcName, "code.lineno": record.lineno},
                exception=record.exc_info[1] if record.exc_info else None,
            )
        except Exception:  # noqa: BLE001 - logging must never break the command
            self.handleError(record)


# --- spans ------------------------------------------------------------------


def _attr(value: Any) -> Any:
    if isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        items = [_attr(v) for v in value if v is not None]
        return items if all(isinstance(i, (str, bool, int, float)) for i in items) else str(value)
    return str(value)


def set_attributes(span: Span, attributes: Mapping[str, Any]) -> None:
    """Set attributes, skipping ``None`` and converting dates and other values."""
    for key, value in attributes.items():
        if value is not None:
            span.set_attribute(key, _attr(value))


def capture_content() -> bool:
    """Whether question and answer text may be recorded on spans."""
    return get_settings().telemetry_capture_content


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Span]:
    """A child span. Exceptions are recorded and set the ERROR status, then re-raised."""
    with tracer.start_as_current_span(name) as current:
        set_attributes(current, attributes)
        yield current


@dataclass
class RootTrace:
    """What a root span exposes to its caller while it is open and after."""

    span: Span
    cost_usd: float = 0.0
    duration_s: float = 0.0
    _parent: RootTrace | None = field(default=None, repr=False)

    @property
    def trace_id(self) -> str | None:
        ctx = self.span.get_span_context()
        return format(ctx.trace_id, "032x") if ctx.is_valid else None


_current_root: contextvars.ContextVar[RootTrace | None] = contextvars.ContextVar(
    "rag_root_trace", default=None
)


@contextmanager
def root_span(name: str, **attributes: Any) -> Iterator[RootTrace]:
    """A span that starts a new trace and sums the cost of every model call inside it.

    On exit it carries ``sentinela.cost_usd.total`` and ``sentinela.duration_s``: with the status,
    these are what a tail-sampling policy reads to keep slow, costly or failed traces.
    """
    started = time.monotonic()
    with tracer.start_as_current_span(name, context=trace.set_span_in_context(trace.INVALID_SPAN)) as current:
        set_attributes(current, attributes)
        root = RootTrace(current, _parent=_current_root.get())
        token = _current_root.set(root)
        try:
            yield root
        finally:
            _current_root.reset(token)
            root.duration_s = time.monotonic() - started
            current.set_attribute("sentinela.cost_usd.total", round(root.cost_usd, 8))
            current.set_attribute("sentinela.duration_s", round(root.duration_s, 3))
            if root._parent is not None:
                root._parent.cost_usd += root.cost_usd


def mark_error(current: Span, error: BaseException) -> None:
    current.record_exception(error)
    current.set_status(Status(StatusCode.ERROR, str(error)))


# --- model calls --------------------------------------------------------------


_usage_scope: contextvars.ContextVar[dict[str, int] | None] = contextvars.ContextVar("usage_scope", default=None)


@contextmanager
def usage_scope() -> Iterator[dict[str, int]]:
    """Sum the tokens of the model calls made inside it (one agent run). Calls without usage are counted in ``missing``."""
    totals = {"prompt_tokens": 0, "completion_tokens": 0, "missing": 0}
    token = _usage_scope.set(totals)
    try:
        yield totals
    finally:
        _usage_scope.reset(token)


def record_model_call(
    current: Span,
    *,
    operation: str,
    model: str,
    duration_s: float,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_usd: float | None = None,
    response_model: str | None = None,
    finish_reason: str | None = None,
) -> None:
    """GenAI attributes on the call's span, the call metrics, and its cost on the root span."""
    totals = _usage_scope.get()
    if totals is not None:
        if input_tokens is None and output_tokens is None:
            totals["missing"] += 1
        else:
            totals["prompt_tokens"] += input_tokens or 0
            totals["completion_tokens"] += output_tokens or 0
    set_attributes(
        current,
        {
            "gen_ai.operation.name": operation,
            "gen_ai.system": "openrouter",
            "gen_ai.request.model": model,
            "gen_ai.response.model": response_model,
            "gen_ai.usage.input_tokens": input_tokens,
            "gen_ai.usage.output_tokens": output_tokens,
            "gen_ai.response.finish_reasons": [finish_reason] if finish_reason else None,
            "sentinela.cost_usd": cost_usd,
        },
    )
    labels = {
        "gen_ai.operation.name": operation, "gen_ai.request.model": model, "sentinela.entrypoint": _entrypoint,
    }  # fmt: skip
    _op_duration.record(duration_s, labels)
    for kind, tokens in (("input", input_tokens), ("output", output_tokens)):
        if tokens is not None:
            _token_usage.record(tokens, {**labels, "gen_ai.token.type": kind})
    if cost_usd is not None:
        _llm_cost.add(cost_usd, labels)
        if (root := _current_root.get()) is not None:
            root.cost_usd += cost_usd

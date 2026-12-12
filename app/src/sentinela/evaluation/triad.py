"""LLM-as-judge for the RAG triad: context relevance, groundedness, answer relevance.

Each judge returns a score in [0, 1] plus the judge's reasoning, so a person can
check whether the score makes sense.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, field_validator

from sentinela import telemetry
from sentinela.rag.answer import Answer, format_sources


@dataclass(frozen=True, slots=True)
class Score:
    value: float  # 0..1
    reason: str


# --- structured outputs -----------------------------------------------------


def _decode_items(items: Any) -> Any:
    """Models sometimes send list items as JSON strings instead of objects."""
    if isinstance(items, str):
        items = json.loads(items)
    if isinstance(items, list):
        return [json.loads(i) if isinstance(i, str) else i for i in items]
    return items


class SourceVerdict(BaseModel):
    source: int = Field(description="source number")
    relevant: bool = Field(description="does the source help answer the question?")
    reason: str = Field(description="justificativa curta")


class ContextVerdict(BaseModel):
    sources: list[SourceVerdict]

    _decode = field_validator("sources", mode="before")(_decode_items)


class ClaimVerdict(BaseModel):
    claim: str = Field(description="one factual claim of the answer")
    supported: bool = Field(description="is the claim supported by the sources?")
    reason: str = Field(description="justificativa curta")


class GroundednessVerdict(BaseModel):
    claims: list[ClaimVerdict] = Field(
        description="every factual claim of the answer; empty if the answer claims nothing"
    )

    _decode = field_validator("claims", mode="before")(_decode_items)


class RelevanceVerdict(BaseModel):
    rating: int = Field(ge=1, le=5, description="1 = does not answer the question, 5 = answers it fully")
    reason: str = Field(description="justificativa curta")


# --- prompts ----------------------------------------------------------------

_JUDGE = "You are a strict judge of a question-answering system about the Ribeirão Preto Official Gazette."

CONTEXT_PROMPT = """For each source, decide whether it contains information useful to answer the question.
A source is relevant if, alone or together with the others, it helps answer. Sources of the same kind of act but on another subject are NOT relevant."""

GROUNDEDNESS_PROMPT = """List the factual claims of the answer (names, dates, amounts, bodies, facts).
For each one, decide whether the text of the sources supports it. Be strict: a claim is supported only if the sources directly support it.
Ignore citation markers such as [1]. If the answer only says it did not find the information, there are no claims: return an empty list."""

RELEVANCE_PROMPT = """Rate from 1 to 5 how well the answer meets the question, without judging whether it is true:
1 = unrelated to the question; 2 = touches it; 3 = answers in part; 4 = answers, with small gaps; 5 = answers completely and directly.
An answer saying the information was not found scores 1, unless the question is impossible to answer."""


def _ask(judge: BaseChatModel, schema: type[BaseModel], instructions: str, body: str) -> BaseModel:
    structured = judge.with_structured_output(schema, method="function_calling")
    result = structured.invoke([SystemMessage(f"{_JUDGE}\n\n{instructions}"), HumanMessage(body)])
    assert isinstance(result, schema)
    return result


# --- metrics ----------------------------------------------------------------


def _traced(metric: str) -> Callable[[Callable[..., Score]], Callable[..., Score]]:
    """One ``sentinela.judge.<metric>`` span per judgement (the judge's chat span goes under it)."""

    def decorate(fn: Callable[..., Score]) -> Callable[..., Score]:
        @functools.wraps(fn)
        def wrapper(judge: BaseChatModel, answer: Answer) -> Score:
            with telemetry.span(f"sentinela.judge.{metric}") as current:
                score = fn(judge, answer)
                current.set_attribute(f"eval.{metric}", score.value)
                telemetry.eval_score.record(score.value, {"eval.metric": metric})
                return score

        return wrapper

    return decorate


@_traced("context_relevance")
def context_relevance(judge: BaseChatModel, answer: Answer) -> Score:
    if not answer.sources:
        return Score(0.0, "no source retrieved")
    verdict = _ask(
        judge, ContextVerdict, CONTEXT_PROMPT,
        f"Question: {answer.question}\n\nSources:\n\n{format_sources(answer.sources)}",
    )  # fmt: skip
    assert isinstance(verdict, ContextVerdict)
    return score_context(verdict, len(answer.sources))


def score_context(verdict: ContextVerdict, n_sources: int) -> Score:
    relevant = {v.source for v in verdict.sources if v.relevant and 1 <= v.source <= n_sources}
    reasons = "; ".join(f"[{v.source}] {'✓' if v.relevant else '✗'} {v.reason}" for v in verdict.sources)
    return Score(len(relevant) / n_sources, reasons)


@_traced("groundedness")
def groundedness(judge: BaseChatModel, answer: Answer) -> Score:
    sources = format_sources(answer.sources) if answer.sources else "(no source)"
    verdict = _ask(
        judge, GroundednessVerdict, GROUNDEDNESS_PROMPT,
        f"Sources:\n\n{sources}\n\nAnswer:\n{answer.text}",
    )  # fmt: skip
    assert isinstance(verdict, GroundednessVerdict)
    return score_groundedness(verdict)


def score_groundedness(verdict: GroundednessVerdict) -> Score:
    if not verdict.claims:
        return Score(1.0, "the answer makes no claims (abstention)")
    supported = sum(c.supported for c in verdict.claims)
    reasons = "; ".join(f"{'✓' if c.supported else '✗'} {c.claim}" for c in verdict.claims)
    return Score(supported / len(verdict.claims), reasons)


@_traced("answer_relevance")
def answer_relevance(judge: BaseChatModel, answer: Answer) -> Score:
    verdict = _ask(
        judge, RelevanceVerdict, RELEVANCE_PROMPT,
        f"Question: {answer.question}\n\nAnswer:\n{answer.text}",
    )  # fmt: skip
    assert isinstance(verdict, RelevanceVerdict)
    return score_relevance(verdict)


def score_relevance(verdict: RelevanceVerdict) -> Score:
    return Score((verdict.rating - 1) / 4, f"{verdict.rating}/5 — {verdict.reason}")


def abstained(answer: Answer) -> bool:
    return answer.abstained

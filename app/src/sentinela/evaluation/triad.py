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
    source: int = Field(description="número da fonte")
    relevant: bool = Field(description="a fonte ajuda a responder a pergunta?")
    reason: str = Field(description="justificativa curta")


class ContextVerdict(BaseModel):
    sources: list[SourceVerdict]

    _decode = field_validator("sources", mode="before")(_decode_items)


class ClaimVerdict(BaseModel):
    claim: str = Field(description="uma afirmação factual da resposta")
    supported: bool = Field(description="a afirmação está apoiada pelas fontes?")
    reason: str = Field(description="justificativa curta")


class GroundednessVerdict(BaseModel):
    claims: list[ClaimVerdict] = Field(
        description="todas as afirmações factuais da resposta; vazio se a resposta não afirma nada"
    )

    _decode = field_validator("claims", mode="before")(_decode_items)


class RelevanceVerdict(BaseModel):
    rating: int = Field(ge=1, le=5, description="1 = não responde a pergunta, 5 = responde totalmente")
    reason: str = Field(description="justificativa curta")


# --- prompts ----------------------------------------------------------------

_JUDGE = "Você é um avaliador rigoroso de um sistema de perguntas e respostas sobre o Diário Oficial de Ribeirão Preto."

CONTEXT_PROMPT = """Para cada fonte, decida se ela contém informação útil para responder a pergunta.
Uma fonte é relevante se, sozinha ou com as outras, ajuda a responder. Fontes do mesmo tipo de ato, mas sobre outro assunto, NÃO são relevantes."""

GROUNDEDNESS_PROMPT = """Liste as afirmações factuais da resposta (nomes, datas, valores, órgãos, fatos).
Para cada uma, decida se ela está apoiada pelo texto das fontes. Seja estrito: uma afirmação só está apoiada se as fontes a sustentam diretamente.
Ignore os marcadores de citação como [1]. Se a resposta apenas diz que não encontrou a informação, não há afirmações: devolva uma lista vazia."""

RELEVANCE_PROMPT = """Avalie de 1 a 5 o quanto a resposta atende à pergunta, sem julgar se é verdadeira:
1 = não tem relação com a pergunta; 2 = tangencia; 3 = responde em parte; 4 = responde, com lacunas pequenas; 5 = responde completa e diretamente.
Uma resposta dizendo que a informação não foi encontrada vale 1, a menos que a pergunta seja impossível de responder."""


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
        return Score(0.0, "nenhuma fonte recuperada")
    verdict = _ask(
        judge, ContextVerdict, CONTEXT_PROMPT,
        f"Pergunta: {answer.question}\n\nFontes:\n\n{format_sources(answer.sources)}",
    )  # fmt: skip
    assert isinstance(verdict, ContextVerdict)
    return score_context(verdict, len(answer.sources))


def score_context(verdict: ContextVerdict, n_sources: int) -> Score:
    relevant = {v.source for v in verdict.sources if v.relevant and 1 <= v.source <= n_sources}
    reasons = "; ".join(f"[{v.source}] {'✓' if v.relevant else '✗'} {v.reason}" for v in verdict.sources)
    return Score(len(relevant) / n_sources, reasons)


@_traced("groundedness")
def groundedness(judge: BaseChatModel, answer: Answer) -> Score:
    sources = format_sources(answer.sources) if answer.sources else "(nenhuma fonte)"
    verdict = _ask(
        judge, GroundednessVerdict, GROUNDEDNESS_PROMPT,
        f"Fontes:\n\n{sources}\n\nResposta:\n{answer.text}",
    )  # fmt: skip
    assert isinstance(verdict, GroundednessVerdict)
    return score_groundedness(verdict)


def score_groundedness(verdict: GroundednessVerdict) -> Score:
    if not verdict.claims:
        return Score(1.0, "a resposta não faz afirmações (abstenção)")
    supported = sum(c.supported for c in verdict.claims)
    reasons = "; ".join(f"{'✓' if c.supported else '✗'} {c.claim}" for c in verdict.claims)
    return Score(supported / len(verdict.claims), reasons)


@_traced("answer_relevance")
def answer_relevance(judge: BaseChatModel, answer: Answer) -> Score:
    verdict = _ask(
        judge, RelevanceVerdict, RELEVANCE_PROMPT,
        f"Pergunta: {answer.question}\n\nResposta:\n{answer.text}",
    )  # fmt: skip
    assert isinstance(verdict, RelevanceVerdict)
    return score_relevance(verdict)


def score_relevance(verdict: RelevanceVerdict) -> Score:
    return Score((verdict.rating - 1) / 4, f"{verdict.rating}/5 — {verdict.reason}")


def abstained(answer: Answer) -> bool:
    return answer.abstained

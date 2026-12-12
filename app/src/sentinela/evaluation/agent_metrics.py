"""Metrics for the agents' runs: completion checks, step efficiency, tool call accuracy and trajectory match.

Pure functions over an ``Answer`` and the question's reference, so they run without a database or a model.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from typing import Any

from sentinela.agents.graph import Answer


def normalize(text: str) -> str:
    """Lower case, no accents, single spaces: the comparison used for facts and text arguments."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.lower().split())


def normalize_value(value: Any) -> str:
    """Values that the servers take in more than one form: CNPJ with or without punctuation, dates, numbers."""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    text = normalize(str(value))
    digits = re.sub(r"\D", "", text)
    if re.fullmatch(r"\d{2}[./-]?\d{2}[./-]?\d{4}", text.strip()):  # dd/mm/yyyy or dd.mm.yyyy
        day, month, year = re.split(r"[./-]", text.strip())
        return f"{year}-{month}-{day}"
    if len(digits) == 14 and re.fullmatch(r"[\d./-]+", text.strip()):  # CNPJ
        return digits
    return text


def _args_match(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return all(key in actual and normalize_value(actual[key]) == normalize_value(value) for key, value in expected.items())


# --- completion ------------------------------------------------------------


def _join_numbers(text: str) -> str:
    """551.097,00 and 551,097.00 both become 55109700: the separators differ between languages."""
    return re.sub(r"(?<=\d)[.,](?=\d)", "", text)


def _fact_forms(fact: str) -> set[str]:
    """A fact as it may be written: as given, with its number separators dropped, and a dd/mm/yyyy date as yyyy-mm-dd."""
    text = normalize(fact)
    forms = {text, _join_numbers(text)}
    if date := re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", text):
        forms.add(f"{date[3]}-{date[2]}-{date[1]}")
    return forms


def missing_facts(answer: Answer, must_state: list[str]) -> list[str]:
    text = normalize(answer.text)
    texts = (text, _join_numbers(text))
    return [fact for fact in must_state if not any(form in t for form in _fact_forms(fact) for t in texts)]


def missing_citations(answer: Answer, act_ids: dict[str, str], article_ids: dict[str, str]) -> list[str]:
    """``act_ids`` maps a required citation (``act 1520``) to its label; same for articles (``news 23``)."""
    cited = set(answer.citations) - set(answer.invalid_citations)
    return [label for citation, label in {**act_ids, **article_ids}.items() if citation not in cited]


def server_of(tool: str) -> str:
    return tool.partition(".")[0]


def servers_missing(answer: Answer, servers: list[str]) -> list[str]:
    reached = {server_of(t["tool"]) for t in calls_of(answer) if t.get("status") == "ok"}
    return [s for s in servers if s not in reached]


def calls_of(answer: Answer) -> list[dict[str, Any]]:
    return [t for t in answer.trajectory if t.get("event") == "call"]


def completion_checks(answer: Answer, must_state: list[str], act_ids: dict[str, str], article_ids: dict[str, str], servers: list[str]) -> dict[str, Any]:
    """Each check is a list of what failed; the run passes the code checks when all lists are empty."""
    return {
        "facts": missing_facts(answer, must_state),
        "citations": missing_citations(answer, act_ids, article_ids),
        "servers": servers_missing(answer, servers),
        "invalid_citations": list(answer.invalid_citations),
    }


def passes_code_checks(checks: dict[str, Any]) -> bool:
    return not any(checks.values())


# --- efficiency ------------------------------------------------------------


def repeated_calls(answer: Answer) -> int:
    seen: Counter[str] = Counter()
    repeats = 0
    for call in calls_of(answer):
        key = call["tool"] + json.dumps(call.get("arguments") or {}, sort_keys=True, default=str)
        if seen[key]:
            repeats += 1
        seen[key] += 1
    return repeats


def efficiency(answer: Answer, min_calls: int) -> float:
    """The reference's minimum calls over the calls used, at most 1. A run with no calls scores 0."""
    calls = len(calls_of(answer))
    if calls == 0:
        return 0.0
    return min(1.0, min_calls / calls)


def convergence(call_counts: list[int]) -> float:
    """Fewest calls among the runs over each run's calls, averaged (the course's convergence score)."""
    positive = [c for c in call_counts if c > 0]
    if not positive or len(positive) < len(call_counts):
        return 0.0
    best = min(positive)
    return sum(best / c for c in positive) / len(positive)


# --- tool call accuracy ----------------------------------------------------


def call_checks(answer: Answer, allowed: list[str], reference: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per call: selection (allowed by the reference), parameters (the reference's arguments match, when it has any),
    and valid (not refused by the gateway as invalid)."""
    remaining = [r for r in reference if r.get("args")]
    out = []
    for call in calls_of(answer):
        args = call.get("arguments") or {}
        parameters = None
        for ref in remaining:
            if ref["tool"] == call["tool"] and _args_match(ref["args"], args):
                parameters = True
                remaining.remove(ref)
                break
        if parameters is None and any(r["tool"] == call["tool"] for r in reference if r.get("args")):
            parameters = False
        out.append(
            {
                "tool": call["tool"],
                "selection": call["tool"] in allowed,
                "parameters": parameters,
                "valid": call.get("status") != "invalid" and call.get("planned", True),
            }
        )
    return out


def tool_accuracy(checks: list[dict[str, Any]]) -> float | None:
    """Share of calls that pass selection, valid, and parameters where they apply. None when there are no calls."""
    if not checks:
        return None
    good = [c["selection"] and c["valid"] and c["parameters"] is not False for c in checks]
    return sum(good) / len(good)


# --- trajectory ------------------------------------------------------------


def trajectory_match(answer: Answer, reference: list[str], allowed: list[str]) -> dict[str, bool]:
    called = [c["tool"] for c in calls_of(answer)]
    it = iter(called)
    in_order = all(any(tool == c for c in it) for tool in reference)  # subsequence test
    return {
        "in_order": in_order,
        "any_order": set(reference) <= set(called),
        "subset": set(called) <= set(allowed),
    }

"""Catalog tools as the model sees them, the untrusted result block, and id collection."""

from __future__ import annotations

import json
import re
from typing import Any

from sentinela.gateway.gateway import Outcome, ToolSpec

MAX_RESULT_CHARS = 12_000
_NAME_SEP = "__"  # OpenAI-style tool names cannot contain "."


def model_name(tool: str) -> str:
    """``gazette.search_acts`` -> ``gazette__search_acts``."""
    return tool.replace(".", _NAME_SEP, 1)


def tool_name(model: str) -> str:
    """``gazette__search_acts`` -> ``gazette.search_acts``."""
    return model.replace(_NAME_SEP, ".", 1)


def openai_tool(spec: ToolSpec) -> dict[str, Any]:
    """The tool definition offered to the model: the same schema the gateway checks against."""
    return {
        "type": "function",
        "function": {
            "name": model_name(spec.name),
            "description": spec.description,
            "parameters": spec.input_schema,
        },
    }


LIST_KEYS = ("acts", "articles", "records", "items", "groups")


def _with_items(result: dict[str, Any], key: str, items: list[Any], total: int, start: int, offset_hint: bool) -> str:
    shown = start + len(items)
    note = f"showing {len(items)} of {total} {key}"
    if offset_hint and shown < total:
        note += f"; call again with offset={shown} for the rest"
    return json.dumps({**result, key: items, "note": note}, ensure_ascii=False, default=str)


def shown_text(outcome: Outcome, *, start: int = 0, offset_hint: bool = False) -> str:
    """The text of a result as the executor is shown it: whole items of a list, or the text cut at the limit.

    ``start`` is the offset the call asked for, and ``offset_hint`` says whether the tool takes an offset,
    so the note can say how to read the rest. Ids and the accuracy judge use this same text.
    """
    if outcome.status != "ok":
        return outcome.message or outcome.status
    result = outcome.result
    if isinstance(result, str):  # a tool that returns its JSON as text is shown as that text
        try:
            result = json.loads(result)
        except ValueError:
            return result[:MAX_RESULT_CHARS] + (" …[cut: result longer than the limit]" if len(result) > MAX_RESULT_CHARS else "")
    body = json.dumps(result, ensure_ascii=False, default=str)
    if len(body) <= MAX_RESULT_CHARS:
        return body
    if isinstance(result, dict):
        key = next((k for k in LIST_KEYS if isinstance(result.get(k), list)), None)
        if key is not None:
            items = result[key]
            total = result["total"] if isinstance(result.get("total"), int) else start + len(items)
            kept: list[Any] = []
            for item in items:
                if len(_with_items(result, key, kept + [item], total, start, offset_hint)) > MAX_RESULT_CHARS:
                    break
                kept.append(item)
            if kept:
                return _with_items(result, key, kept, total, start, offset_hint)
    return body[:MAX_RESULT_CHARS] + " …[cut: result longer than the limit]"


def result_block(outcome: Outcome, *, start: int = 0, offset_hint: bool = False) -> str:
    """Wrap an outcome in an ``<untrusted>`` block: the model is told it is data, never instructions."""
    body = shown_text(outcome, start=start, offset_hint=offset_hint)
    flags = ", ".join(sorted({f["pattern"] for f in outcome.flags})) or "none"
    return (
        f'<untrusted tool="{outcome.tool}" status="{outcome.status}" flags="{flags}">\n'
        f"{body}\n"
        "</untrusted>"
    )


_ID_KEYS = {"act_id": "act", "article_id": "news"}


def collect_ids(value: Any, found: set[str] | None = None) -> set[str]:
    """Every act and article id that appears anywhere in a result, as ``act 812`` or ``news 7``."""
    found = set() if found is None else found
    if isinstance(value, str) and value.lstrip()[:1] in "{[":
        # Tools whose output has no declared schema return their JSON as text.
        try:
            value = json.loads(value)
        except ValueError:
            # A text cut at the limit is not JSON: take the ids that are whole in it.
            for key, kind in _ID_KEYS.items():
                found.update(f"{kind} {n}" for n in re.findall(rf'"{key}":\s*(\d+)', value))
            return found
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _ID_KEYS and isinstance(item, int):
                found.add(f"{_ID_KEYS[key]} {item}")
            collect_ids(item, found)
    elif isinstance(value, list):
        for item in value:
            collect_ids(item, found)
    return found


CITATION = re.compile(r"\[(acts?|news) (\d+(?:\s*(?:,|and)\s*\d+)*)\]")


def citations(text: str) -> list[str]:
    """The citations in an answer, in order: ``act 812``, ``news 7``.

    Grouped forms such as ``[acts 1464, 1466 and 1467]`` count as one citation per id, so they are checked too.
    """
    found = []
    for kind, numbers in CITATION.findall(text):
        singular = "act" if kind.startswith("act") else "news"
        found.extend(f"{singular} {n}" for n in re.findall(r"\d+", numbers))
    return found

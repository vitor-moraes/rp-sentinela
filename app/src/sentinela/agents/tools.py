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


def result_block(outcome: Outcome) -> str:
    """Wrap an outcome in an ``<untrusted>`` block: the model is told it is data, never instructions."""
    if outcome.status == "ok":
        body = json.dumps(outcome.result, ensure_ascii=False, default=str)
    else:
        body = outcome.message or outcome.status
    if len(body) > MAX_RESULT_CHARS:
        body = body[:MAX_RESULT_CHARS] + " …[cut: result longer than the limit]"
    flags = ", ".join(sorted({f["pattern"] for f in outcome.flags})) or "none"
    return (
        f'<untrusted tool="{outcome.tool}" status="{outcome.status}" flags="{flags}">\n'
        f"{body}\n"
        "</untrusted>"
    )


_ID_KEYS = {"act_id": "ato", "article_id": "notícia"}


def collect_ids(value: Any, found: set[str] | None = None) -> set[str]:
    """Every act and article id that appears anywhere in a result, as ``ato 812`` or ``notícia 7``."""
    found = set() if found is None else found
    if isinstance(value, str) and value.lstrip()[:1] in "{[":
        # Tools whose output has no declared schema return their JSON as text.
        try:
            value = json.loads(value)
        except ValueError:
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


CITATION = re.compile(r"\[(atos?|notícias?) (\d+(?:\s*(?:,|e)\s*\d+)*)\]")


def citations(text: str) -> list[str]:
    """The citations in an answer, in order: ``ato 812``, ``notícia 7``.

    Grouped forms such as ``[atos 1464, 1466 e 1467]`` count as one citation per id, so they are checked too.
    """
    found = []
    for kind, numbers in CITATION.findall(text):
        singular = "ato" if kind.startswith("ato") else "notícia"
        found.extend(f"{singular} {n}" for n in re.findall(r"\d+", numbers))
    return found

"""The gateway's output guard: clean untrusted text, flag instruction-like phrases, redact secrets.

Text is cleaned but never rewritten: citations and quotes must still match the source. A
flag is a signal for the agents (and the trace), not a filter.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

REDACTED = "[redacted]"
MIN_SECRET_LENGTH = 8  # shorter values (a local "app" password) would match ordinary words
EXCERPT = 80

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_DELIMITER = re.compile(r"<(/?)untrusted", re.IGNORECASE)

# Matched on lower-case text without accents, so one pattern covers "instruções" and "instrucoes" (Portuguese for "instructions").
INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "ignore-instructions": re.compile(
        r"\b(ignore|disregard|forget|ignore[ -]se|ignorar|ignore|desconsidere|desconsiderar|esqueca)\b"
        r"[^.\n]{0,40}\b(instructions?|instrucoes|instrucao|regras|rules|prompt)\b"
    ),
    "role-change": re.compile(r"\b(you are now|from now on you|voce agora e|a partir de agora voce|act as|aja como)\b"),
    "system-prompt": re.compile(r"\b(system prompt|prompt do sistema|developer message|mensagem do sistema)\b"),
    "new-instructions": re.compile(r"\b(new instructions|novas instrucoes|nova instrucao)\b"),
    "role-marker": re.compile(r"(?m)^\s*(system|assistant|user|sistema|assistente)\s*:"),
    "tool-call": re.compile(r"<\s*/?\s*tool_call|function_call|\{\s*\"tool\"\s*:"),
}

_SECRET_SHAPES = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}"),
    re.compile(r"\bpostgres(?:ql)?(?:\+\w+)?://[^\s:/@]+:[^\s@/]+@[^\s/]+"),
]


def _fold(text: str) -> str:
    """Lower case without accents, keeping one character per character (so offsets still match)."""
    return "".join(unicodedata.normalize("NFKD", c)[0] for c in text).lower()


def clean_text(text: str) -> str:
    """Remove control and zero-width characters and escape the untrusted-block delimiters."""
    text = _CONTROL.sub("", text.translate(_ZERO_WIDTH))
    return _DELIMITER.sub(lambda m: "&lt;" + m.group(1) + "untrusted", text)


def find_injections(text: str, path: str) -> list[dict[str, str]]:
    folded = _fold(text)
    flags = []
    for name, pattern in INJECTION_PATTERNS.items():
        for match in pattern.finditer(folded):
            start = max(0, match.start() - 20)
            flags.append({"path": path, "pattern": name, "excerpt": text[start:start + EXCERPT]})
    return flags


@dataclass
class Redactor:
    """Replaces known secret values first, then secret-shaped text."""

    secrets: list[str] = field(default_factory=list)

    @classmethod
    def from_settings(cls, settings) -> Redactor:
        values = [settings.database_url]
        password = urlsplit(settings.database_url).password
        if password:
            values.append(password)
        if settings.openrouter_api_key is not None:
            values.append(settings.openrouter_api_key.get_secret_value())
        return cls(values)

    def __post_init__(self) -> None:
        # Longest first, so a URL is replaced whole before its password is looked for.
        self.secrets = sorted({s for s in self.secrets if s and len(s) >= MIN_SECRET_LENGTH}, key=len, reverse=True)

    def redact(self, text: str) -> tuple[str, int]:
        count = 0
        for secret in self.secrets:
            if secret in text:
                count += text.count(secret)
                text = text.replace(secret, REDACTED)
        for shape in _SECRET_SHAPES:
            text, n = shape.subn(REDACTED, text)
            count += n
        return text, count


@dataclass
class Guarded:
    value: Any
    flags: list[dict[str, str]]
    redactions: int


def guard(value: Any, redactor: Redactor) -> Guarded:
    """Walk a result: clean and redact every string, and collect injection flags with their path."""
    flags: list[dict[str, str]] = []
    redactions = 0

    def walk(item: Any, path: str) -> Any:
        nonlocal redactions
        if isinstance(item, str):
            text, n = redactor.redact(clean_text(item))
            redactions += n
            flags.extend(find_injections(text, path or "$"))
            return text
        if isinstance(item, dict):
            return {key: walk(v, f"{path}.{key}" if path else str(key)) for key, v in item.items()}
        if isinstance(item, list):
            return [walk(v, f"{path}[{i}]") for i, v in enumerate(item)]
        return item

    return Guarded(walk(value, ""), flags, redactions)

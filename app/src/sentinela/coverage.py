"""The ``Coverage:`` line that the MCP servers state in their instructions.

A server reads the dates it holds when it starts and says them in one line, for example
``Coverage: news articles published from 2026-12-10 to 2026-12-12.``. The gateway keeps only
a line of this exact shape, so nothing else from a server's instructions reaches the agents.
"""

from __future__ import annotations

import re
from datetime import date

PREFIX = "Coverage: "

_LINE = re.compile(
    r"^Coverage: (?:"
    r"(?:Official Gazette editions|news articles) published from \d{4}-\d{2}-\d{2} to \d{4}-\d{2}-\d{2}\."
    r"|no (?:Official Gazette editions|news articles) are stored\."
    r")$"
)


def line(label: str, first: date | None, last: date | None) -> str:
    """The line for a source, for example ``line("news articles", d1, d2)``."""
    if first is None or last is None:
        return f"Coverage: no {label} are stored."
    return f"Coverage: {label} published from {first.isoformat()} to {last.isoformat()}."


def find(instructions: str | None) -> str | None:
    """The coverage line in a server's instructions, or None if there is no well-formed one."""
    for text in (instructions or "").splitlines():
        if _LINE.match(text.strip()):
            return text.strip()
    return None

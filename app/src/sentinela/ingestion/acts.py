"""Split an edition into acts (portarias, decretos, extratos, editais: orders, decrees, summaries, notices).

Uses the layout from ``parse.Line``: section and department headings are
recognised by font size, act titles by being bold, centered, upper-case and
starting with a known act keyword. Sub-headings inside an act (``CAPÍTULO I``,
``DAS DISPOSIÇÕES GERAIS``, ``ANEXO I``) do not match the keywords, so they
stay in the act's content.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from sentinela.ingestion.parse import Line

SECTION_MIN_SIZE = 8.8  # e.g. "PODER EXECUTIVO" (9.0 pt)
DEPARTMENT_MIN_SIZE = 7.8  # e.g. "Gabinete do Prefeito" (8.4 pt); body text is 6.8 pt

ACT_KEYWORDS = (
    "ADJUDICAÇÃO", "APLICAÇÃO", "ARQUIVAMENTO", "ATA", "ATO", "AUTO", "AVISO",
    "COMUNICADO", "CONVOCAÇÃO", "DECRETO", "DELIBERAÇÃO", "DESPACHO", "EDITAL",
    "ERRATA", "EXTRATO", "HOMOLOGAÇÃO", "INSTRUÇÃO", "LEI", "NOTIFICAÇÃO",
    "PORTARIA", "RATIFICAÇÃO", "RESOLUÇÃO", "RESULTADO", "RESUMO", "RESUMOS",
    "RETIFICAÇÃO", "TERMO",
)  # fmt: skip
_ACT_TITLE_RE = re.compile(rf"^({'|'.join(ACT_KEYWORDS)})\b", re.UNICODE)


@dataclass(slots=True)
class Act:
    seq: int
    section: str | None
    department: str | None
    act_type: str
    title: str
    page_start: int
    page_end: int
    lines: list[str]

    @property
    def content(self) -> str:
        return "\n".join(self.lines)


def _is_section(line: Line) -> bool:
    return line.bold and line.size >= SECTION_MIN_SIZE


def _is_department(line: Line) -> bool:
    return line.bold and DEPARTMENT_MIN_SIZE <= line.size < SECTION_MIN_SIZE


def act_title_type(line: Line) -> str | None:
    """Return the act type (e.g. ``"portaria"``) if the line is an act title."""
    text = line.text
    if not (line.bold and line.centered) or " | " in text or text != text.upper():
        return None
    match = _ACT_TITLE_RE.match(text)
    return match.group(1).lower() if match else None


def split_acts(lines: Iterable[Line]) -> list[Act]:
    acts: list[Act] = []
    section: str | None = None
    department: str | None = None
    current: Act | None = None

    def close() -> None:
        nonlocal current
        if current and len(current.lines) > 1:  # drop acts that are only a title
            acts.append(current)
        current = None

    def open_act(act_type: str, title: str, page: int) -> Act:
        return Act(
            seq=len(acts), section=section, department=department, act_type=act_type,
            title=title, page_start=page, page_end=page, lines=[title],
        )  # fmt: skip

    for line in lines:
        if _is_section(line):
            close()
            section, department = line.text, None
            continue
        if _is_department(line):
            close()
            department = line.text
            continue

        act_type = act_title_type(line)
        if act_type:
            close()
            current = open_act(act_type, line.text, line.page)
            continue

        if current is None:
            # Text under a department before any recognised act title.
            current = open_act("other", department or section or "Sem título", line.page)
        current.lines.append(line.text)
        current.page_end = line.page

    close()
    return acts

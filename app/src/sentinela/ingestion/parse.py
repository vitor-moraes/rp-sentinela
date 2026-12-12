"""Turn a gazette PDF into visual lines that keep font size, weight and position.

The Diário Oficial (gazette) has a regular layout, and the layout is what tells us where
an act starts:

* section headings (``PODER EXECUTIVO``)       - bold, ~9.0 pt
* department headings (``Gabinete do Prefeito``) - bold, ~8.4 pt
* act titles (``PORTARIA Nº 1763``)            - bold, body size, centered

Table cells on the same baseline are merged into one row joined by ``" | "``,
so a tender table row stays together instead of becoming one value per line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

SAME_ROW_TOLERANCE = 2.0  # points between baselines still treated as one row
CELL_GAP = 12.0  # horizontal gap (points) that separates two table cells
CENTER_TOLERANCE = 30.0  # how far from the page centre a centered line may be
LEFT_MARGIN_SLACK = 20.0  # lines starting this close to the margin are not "centered"

_BOLD_FLAG = 16
_HEADER_RE = re.compile(r"^Diário Oficial nº .*•")
_FOOTER_RE = re.compile(r"^ESTE DOCUMENTO FOI ASSINADO DIGITALMENTE", re.IGNORECASE)
_PAGE_NUMBER_RE = re.compile(r"^\d{1,3}$")


@dataclass(frozen=True, slots=True)
class Line:
    page: int  # 1-based
    text: str
    size: float
    bold: bool
    centered: bool


def _is_boilerplate(text: str) -> bool:
    return bool(_HEADER_RE.match(text) or _FOOTER_RE.match(text) or _PAGE_NUMBER_RE.match(text))


def _page_lines(page: pymupdf.Page, page_no: int) -> list[Line]:
    spans = [
        span
        for block in page.get_text("dict", sort=True)["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
        if span["text"].strip()
    ]
    # Group spans into visual rows by baseline, then order each row left to right.
    spans.sort(key=lambda s: (round(s["origin"][1], 1), s["bbox"][0]))
    rows: list[list[dict]] = []
    for span in spans:
        if rows and abs(rows[-1][0]["origin"][1] - span["origin"][1]) <= SAME_ROW_TOLERANCE:
            rows[-1].append(span)
        else:
            rows.append([span])

    text_left = min((s["bbox"][0] for s in spans), default=0.0)
    page_mid = page.rect.width / 2
    lines: list[Line] = []
    for row in rows:
        row.sort(key=lambda s: s["bbox"][0])
        parts = [row[0]["text"].strip()]
        for prev, cur in zip(row, row[1:]):
            sep = " | " if cur["bbox"][0] - prev["bbox"][2] > CELL_GAP else " "
            parts.append(sep + cur["text"].strip())
        text = "".join(parts).strip()
        if _is_boilerplate(text):
            continue

        x0, x1 = row[0]["bbox"][0], row[-1]["bbox"][2]
        first = row[0]
        lines.append(
            Line(
                page=page_no,
                text=text,
                size=round(max(s["size"] for s in row), 1),
                bold=bool(first["flags"] & _BOLD_FLAG),
                centered=(
                    x0 - text_left > LEFT_MARGIN_SLACK
                    and abs((x0 + x1) / 2 - page_mid) <= CENTER_TOLERANCE
                ),
            )
        )
    return lines


def parse_pdf(path: Path) -> list[Line]:
    """All content lines of the edition, without page headers, footers and the Sumário (table of contents)."""
    lines: list[Line] = []
    with pymupdf.open(path) as doc:
        for index, page in enumerate(doc):
            page_lines = _page_lines(page, index + 1)
            if page_lines and page_lines[0].text.upper() == "SUMÁRIO":
                continue  # table of contents: repeats the headings, adds nothing
            lines.extend(page_lines)
    return lines

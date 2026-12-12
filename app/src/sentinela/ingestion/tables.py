"""Tender award tables: put each supplier above its own rows.

In "EDITAL DE ADJUDICAÇÃO" (award notice) acts the PDF prints, for each supplier, the table
header, the rows, and only then the supplier (name, CNPJ, address and
"VALOR EMPRESA"). Read in that order, nothing says which rows belong to which
supplier. This module finds those blocks and rewrites them as::

    Fornecedor: ACME LTDA | CNPJ 12.345.678/0001-90 | Valor empresa: R$ 1.234,00
    Endereço: RUA X, 10 - CEP: 14000-000 - RIBEIRÃO PRETO - SP
    LOTE | ITEM | QTDE | MARCA | VALOR UNITÁRIO | TOTAL DO LOTE
    1 | 1 | 10,0000 | ACME | 123,4000 | 1.234,00

Acts that do not follow the pattern are returned unchanged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

SUPPLIER_PREFIX = "Fornecedor:"

_HEADER = re.compile(r"^(LOTE \| )?ITEM \|")
_MONEY = r"\d{1,3}(?:\.\d{3})*,\d{2}"
_ROW_LAST_CELL = re.compile(rf"^{_MONEY}$")
_CNPJ = re.compile(r"CNPJ?\s*:?\s*(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})")
_TOTAL = re.compile(rf"R\$\s*({_MONEY})")
_VALOR_EMPRESA = re.compile(r"\s*\|?\s*VALOR EMPRESA\s*\|?\s*")
_CLOSING = re.compile(r"^(Ribeirão Preto, \d|Lotes? +frustrados?)", re.IGNORECASE)


@dataclass
class SupplierBlock:
    header: str
    rows: list[str] = field(default_factory=list)
    footer: list[str] = field(default_factory=list)  # raw lines, as printed after the rows

    @property
    def name(self) -> str | None:
        for line in self.footer:
            text = _clean(line)
            if text and not _CNPJ.search(line):
                return text
        return None

    @property
    def cnpj(self) -> str | None:
        for line in self.footer:
            if match := _CNPJ.search(line):
                return match.group(1)
        return None

    @property
    def total(self) -> Decimal | None:
        for line in self.footer:
            if match := _TOTAL.search(line):
                return parse_money(match.group(1))
        return None

    @property
    def address(self) -> list[str]:
        name = self.name
        lines = []
        for line in self.footer:
            if _CNPJ.search(line):
                continue
            text = _clean(line)
            if text and text != name:
                lines.append(text)
        return lines

    @property
    def rows_total(self) -> Decimal:
        return sum((parse_money(row.rsplit(" | ", 1)[1]) for row in self.rows), Decimal(0))

    @property
    def totals_match(self) -> bool:
        return self.total is not None and self.total == self.rows_total

    def render(self) -> list[str]:
        total = f" | Valor empresa: R$ {format_money(self.total)}" if self.total is not None else ""
        lines = [f"{SUPPLIER_PREFIX} {self.name} | CNPJ {self.cnpj}{total}"]
        if self.address:
            lines.append("Endereço: " + " - ".join(self.address))
        return [*lines, self.header, *self.rows]


@dataclass
class AwardTables:
    before: list[str]
    blocks: list[SupplierBlock]
    after: list[str]

    def render(self) -> list[str]:
        return [*self.before, *(line for b in self.blocks for line in b.render()), *self.after]


def is_table_header(line: str) -> bool:
    return bool(_HEADER.match(line))


def parse_money(text: str) -> Decimal:
    return Decimal(text.replace(".", "").replace(",", "."))


def format_money(value: Decimal) -> str:
    integer, cents = f"{value:.2f}".split(".")
    return f"{int(integer):,}".replace(",", ".") + "," + cents


def _clean(line: str) -> str:
    """Footer line without the "VALOR EMPRESA" label and the "R$ x" value merged into it."""
    text = _VALOR_EMPRESA.sub(" ", line)
    text = _TOTAL.sub("", text)
    return text.strip(" |")


def _is_row(line: str) -> bool:
    cells = line.split(" | ")
    return len(cells) >= 3 and cells[0].strip().isdigit() and bool(_ROW_LAST_CELL.match(cells[-1].strip()))


def parse_award_tables(lines: list[str]) -> AwardTables | None:
    """Split an act into the text before the tables, the supplier blocks and the text after."""
    first = next((i for i, line in enumerate(lines) if _HEADER.match(line)), None)
    if first is None:
        return None

    before, blocks, after = lines[:first], [], []
    current: SupplierBlock | None = None
    for line in lines[first:]:
        if after or (_CLOSING.match(line) and current is not None):
            after.append(line)
        elif _HEADER.match(line):
            current = SupplierBlock(header=line)
            blocks.append(current)
        elif current is not None and _is_row(line) and not current.footer:
            current.rows.append(line)
        elif current is not None:
            current.footer.append(line)

    if not blocks or any(not b.rows or not b.name or not b.cnpj for b in blocks):
        return None
    return AwardTables(before, blocks, after)


def restructure_awards(lines: list[str]) -> tuple[list[str], AwardTables | None]:
    """Return the act's lines with suppliers moved above their rows, and the parsed tables.

    When the act has no award tables (or they don't parse cleanly) the lines come
    back unchanged and the tables are ``None``.
    """
    tables = parse_award_tables(lines)
    if tables is None:
        return lines, None
    return tables.render(), tables

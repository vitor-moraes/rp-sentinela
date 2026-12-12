"""Award records: turn the parsed award tables of an EDITAL DE ADJUDICAÇÃO into rows.

``tables.parse_award_tables`` splits an act into its header text, supplier
blocks and closing. This module reads the tender details from the header and
the closing date, and turns every supplier block and its rows into an
``AwardRecord`` with its ``AwardItem``s. Nothing is stored here: ``db`` does that.

An act whose tables cannot be read cleanly yields no records and a reason, so
the act is still stored and the failure can be counted and logged.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from rag.ingestion.pii import mask_cpf
from rag.ingestion.tables import AwardTables, parse_money

_TENDER = re.compile(
    r"(Pregão (?:Eletrônico|Presencial)|Concorrência|Tomada de Preços"
    r"|Dispensa de Licitação|Inexigibilidade de Licitação)\s+nº\s*(\d+/\d{4})",
    re.IGNORECASE,
)
_PROCESS = re.compile(r"Processo nº\s*(\d+/\d{4})", re.IGNORECASE)
_OBJECT = re.compile(r"^Objeto:\s*(.*)")
_PREAMBLE = re.compile(r"^O\(s\) Secretário")
_CLOSING_DATE = re.compile(r"Ribeirão Preto,\s*(\d{1,2}) de ([^\W\d_]+) de (\d{4})", re.IGNORECASE)
_ARTICLE = re.compile(r"^(?:a|o|as|os) ", re.IGNORECASE)
_PRICE_REGISTRATION = "registro de preços"
# Individuals are printed with the first 8 or 9 digits of their CPF before the name.
_CPF_PREFIX = re.compile(r"^\d{2,3}\.?\d{3}\.?\d{2,3}\s+")
MONTHS = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}  # fmt: skip


@dataclass(slots=True)
class AwardItem:
    seq: int  # row order inside the supplier block
    lot: int
    item: int
    quantity: Decimal
    brand: str | None
    unit_price: Decimal
    total: Decimal


@dataclass(slots=True)
class AwardRecord:
    seq: int  # supplier block order inside the act
    modality: str | None
    tender_number: str | None
    process_number: str | None
    object: str | None
    buyer: str | None
    act_date: date | None
    price_registration: bool
    supplier_name: str  # CPF-masked
    cnpj: str  # 14 digits
    total: Decimal | None  # declared VALOR EMPRESA
    totals_match: bool
    items: list[AwardItem] = field(default_factory=list)


@dataclass(slots=True)
class Extraction:
    records: list[AwardRecord]
    reason: str | None = None  # set when the tables exist but produced no records


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def tender_details(before: list[str]) -> dict[str, str | None]:
    """Modality, tender number, process number, object and buyer from the text above the tables."""
    details: dict[str, str | None] = {
        "modality": None, "tender_number": None, "process_number": None,
        "object": None, "buyer": None,
    }  # fmt: skip
    for line in before:
        if details["modality"] is None and (match := _TENDER.search(line)):
            details["modality"], details["tender_number"] = match.group(1), match.group(2)
        if details["process_number"] is None and (match := _PROCESS.search(line)):
            details["process_number"] = match.group(1)

    for i, line in enumerate(before):
        if match := _OBJECT.match(line):
            parts = [match.group(1)]
            for following in before[i + 1 :]:
                if _PREAMBLE.match(following):
                    break
                parts.append(following)
            text = " ".join(p.strip() for p in parts if p.strip())
            details["object"] = text or None
            if ", para " in text:
                buyer = text.rsplit(", para ", 1)[1].strip().rstrip(".").strip()
                buyer = _ARTICLE.sub("", buyer) or None
                details["buyer"] = buyer or None
            break
    return details


def closing_date(after: list[str]) -> date | None:
    """Signing date from a closing line such as "Ribeirão Preto, 09 de Novembro de 2026."."""
    for line in after:
        if match := _CLOSING_DATE.search(line):
            month = MONTHS.get(_strip_accents(match.group(2).lower()))
            if month:
                return date(int(match.group(3)), month, int(match.group(1)))
    return None


def _supplier_name(printed: str) -> str:
    """Supplier name with any CPF digits removed (full, partial or the leading prefix)."""
    return mask_cpf(_CPF_PREFIX.sub("[CPF] ", printed))


def normalize_cnpj(printed: str | None) -> str | None:
    if printed is None:
        return None
    digits = re.sub(r"\D", "", printed)
    return digits if len(digits) == 14 else None


def parse_item(seq: int, row: str) -> AwardItem | None:
    """One table row: ``lot | item | qty | [brand |] unit price | total``."""
    cells = [c.strip() for c in row.split(" | ")]
    if len(cells) == 6:
        lot, item, quantity, brand, unit_price, total = cells
    elif len(cells) == 5:
        lot, item, quantity, unit_price, total = cells
        brand = None
    else:
        return None
    try:
        return AwardItem(
            seq, int(lot), int(item), parse_money(quantity), brand or None,
            parse_money(unit_price), parse_money(total),
        )  # fmt: skip
    except (ValueError, ArithmeticError):
        return None


def extract_awards(tables: AwardTables | None) -> Extraction:
    """Award records for one act. All or nothing: any unreadable part means no records."""
    if tables is None:
        return Extraction([], "award tables did not parse cleanly")

    details = tender_details(tables.before)
    act_date = closing_date(tables.after)
    price_registration = bool(details["object"]) and (
        details["object"].casefold().startswith(_PRICE_REGISTRATION)
    )

    records: list[AwardRecord] = []
    for seq, block in enumerate(tables.blocks):
        cnpj = normalize_cnpj(block.cnpj)
        if cnpj is None:
            return Extraction([], f"supplier block {seq + 1}: CNPJ does not have 14 digits")
        items: list[AwardItem] = []
        for row_seq, row in enumerate(block.rows):
            item = parse_item(row_seq, row)
            if item is None:
                cells = len(row.split(" | "))
                return Extraction([], f"supplier block {seq + 1}: row with {cells} cells, expected 5 or 6")
            items.append(item)
        records.append(
            AwardRecord(
                seq=seq, act_date=act_date, price_registration=price_registration,
                supplier_name=_supplier_name(block.name or ""), cnpj=cnpj, total=block.total,
                totals_match=block.totals_match, items=items, **details,
            )  # fmt: skip
        )
    return Extraction(records)

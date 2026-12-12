"""Award records: items, tender details, closing date, CNPJ, CPF prefixes and the golden set.

The golden set (tests/fixtures/awards/golden.yaml) holds the expected records of
four real award acts. The act text in the fixtures has the CPF prefixes of
individuals already replaced by "[CPF]", so it can be versioned.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from rag.ingestion.awards import (
    closing_date,
    extract_awards,
    normalize_cnpj,
    parse_item,
    tender_details,
    _supplier_name,
)
from rag.ingestion.tables import restructure_awards

FIXTURES = Path(__file__).parent / "fixtures" / "awards"
GOLDEN = yaml.safe_load((FIXTURES / "golden.yaml").read_text(encoding="utf-8"))


def test_six_cell_row_has_brand():
    item = parse_item(0, "1 | 1 | 25,0000 | METALCASTY | 419,0000 | 10.475,00")
    assert item.lot == 1 and item.item == 1
    assert item.quantity == Decimal("25.0000")
    assert item.brand == "METALCASTY"
    assert item.unit_price == Decimal("419.0000")
    assert item.total == Decimal("10475.00")


def test_five_cell_row_has_no_brand():
    item = parse_item(3, "4 | 4 | 10.600,0000 | 2,0600 | 21.836,00")
    assert item.brand is None
    assert item.quantity == Decimal("10600.0000")
    assert item.total == Decimal("21836.00")
    assert item.seq == 3


@pytest.mark.parametrize("row", ["1 | 1 | 2 | 3 | 4 | 5 | 6", "1 | 1 | 10,00", "1 | x | 1,0000 | 1,0000 | 1,00"])
def test_unexpected_row_shape_is_rejected(row):
    assert parse_item(0, row) is None


def test_pregao_and_process_on_one_line():
    lines = [
        "EDITAL DE ADJUDICAÇÃO",
        "Pregão Eletrônico nº 0127/2026 - Processo nº 123742/2026",
        "Objeto: Registro de preços para aquisição de hortifruti para a Secretaria Municipal de Educação, conforme edital e seus anexos, para SECRETARIA MUNICIPAL",
        "DE EDUCAÇÃO.",
        "O(s) Secretário(s) subscrito(s), no uso das atribuições que lhe são conferidas por lei, ADJUDICA",
    ]
    details = tender_details(lines)
    assert details["modality"] == "Pregão Eletrônico"
    assert details["tender_number"] == "0127/2026"
    assert details["process_number"] == "123742/2026"
    assert details["buyer"] == "SECRETARIA MUNICIPAL DE EDUCAÇÃO"
    assert details["object"].endswith("SECRETARIA MUNICIPAL DE EDUCAÇÃO.")


def test_pregao_and_process_on_two_lines():
    lines = [
        "Pregão Eletrônico nº 0112/2026",
        "Processo nº 123080/2026",
        "Objeto: Registro de Preços para aquisição de Mangueiras, para SECRETARIA DE ÁGUA E ESGOTOS DE RIBEIRÃO PRETO.",
    ]
    details = tender_details(lines)
    assert details["tender_number"] == "0112/2026"
    assert details["process_number"] == "123080/2026"


def test_object_without_buying_body_has_no_buyer():
    details = tender_details(["Objeto: Aquisição de cadeiras giratórias, conforme edital."])
    assert details["object"] == "Aquisição de cadeiras giratórias, conforme edital."
    assert details["buyer"] is None


def test_buyer_drops_the_article():
    details = tender_details(["Objeto: Registro de Preços para contratação, para a SECRETARIA MUNICIPAL DA ADMINISTRAÇÃO."])
    assert details["buyer"] == "SECRETARIA MUNICIPAL DA ADMINISTRAÇÃO"


@pytest.mark.parametrize(
    ("closing", "expected"),
    [
        ("Ribeirão Preto, 09 de Novembro de 2026.", date(2026, 11, 9)),
        ("Ribeirão Preto, 05 de novembro de 2026.", date(2026, 11, 5)),
        ("Ribeirão Preto, 1 de março de 2026.", date(2026, 3, 1)),
    ],
)
def test_closing_date_in_any_case(closing, expected):
    assert closing_date([closing, "JOSÉ RUI INFANTE BONATTO"]) == expected


def test_closing_date_after_failed_lots():
    after = ["Lotes frustrados por não restar licitante(s) classificado(s): 31, 40", "Ribeirão Preto, 11 de Novembro de 2026."]
    assert closing_date(after) == date(2026, 11, 11)


def test_no_closing_date_is_none():
    assert closing_date(["Lote frustrado por não restar licitante(s) classificado(s): 8"]) is None


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("CNP: 13.780.677/0001-31", "13780677000131"),
        ("CNPJ: 26.348.501/0001-57", "26348501000157"),
        ("13780677000131", "13780677000131"),
        ("13.780.677/0001", None),
        (None, None),
    ],
)
def test_cnpj_is_stored_as_14_digits(printed, expected):
    assert normalize_cnpj(printed) == expected


def test_individual_supplier_with_full_cpf_is_masked():
    assert _supplier_name("JOÃO DA SILVA 123.456.789-09") == "JOÃO DA SILVA [CPF]"


def test_individual_supplier_with_cpf_prefix_is_masked():
    assert _supplier_name("60.265.452 RENAN VENANCIO DA CUNHA") == "[CPF] RENAN VENANCIO DA CUNHA"
    assert _supplier_name("53857005 LEANDRO BOFFO LOBO") == "[CPF] LEANDRO BOFFO LOBO"


def test_company_names_are_not_touched():
    assert _supplier_name("3M DO BRASIL LTDA") == "3M DO BRASIL LTDA"
    assert _supplier_name("RUA 123 COMERCIO LTDA") == "RUA 123 COMERCIO LTDA"


def test_act_with_one_unreadable_row_produces_no_records():
    lines = [
        "Pregão Eletrônico nº 0127/2026",
        "Processo nº 123742/2026",
        "Objeto: Aquisição de cadeiras.",
        "LOTE | ITEM | QTDE | MARCA | VALOR UNITÁRIO | TOTAL DO LOTE",
        "1 | 1 | 1,0000 | 1,0000 | 1,00",
        "1 | 2 | 1,0000 | 1,0000 | 1,0000 | 1,00 | 1,00",
        "EMPRESA UM LTDA",
        "CNPJ: 26.348.501/0001-57 | VALOR EMPRESA",
        "RUA X | R$ 2,00",
    ]
    lines, tables = restructure_awards(lines)
    extraction = extract_awards(tables)
    assert extraction.records == []
    assert extraction.reason == "supplier block 1: row with 7 cells, expected 5 or 6"


def test_mismatched_block_is_kept_and_flagged():
    lines = [
        "Pregão Eletrônico nº 0127/2026",
        "Processo nº 123742/2026",
        "Objeto: Aquisição de cadeiras.",
        "LOTE | ITEM | QTDE | MARCA | VALOR UNITÁRIO | TOTAL DO LOTE",
        "1 | 1 | 1,0000 | 1,0000 | 1,00",
        "EMPRESA UM LTDA",
        "CNPJ: 26.348.501/0001-57 | VALOR EMPRESA",
        "RUA X | R$ 2,00",
    ]
    _, tables = restructure_awards(lines)
    record = extract_awards(tables).records[0]
    assert record.total == Decimal("2.00")
    assert record.items[0].total == Decimal("1.00")
    assert record.totals_match is False


def _golden_params():
    for act in GOLDEN:
        for record in act["records"]:
            yield pytest.param(act["file"], record["seq"], record, id=f"{act['file']}#{record['seq']}")


@pytest.mark.parametrize(("file", "seq", "expected"), list(_golden_params()))
def test_golden_records_match_field_by_field(file, seq, expected):
    lines = (FIXTURES / file).read_text(encoding="utf-8").splitlines()
    _, tables = restructure_awards(lines)
    extraction = extract_awards(tables)
    assert extraction.reason is None, f"{file}: {extraction.reason}"
    record = extraction.records[seq]

    header = {k: v for k, v in expected.items() if k != "items"}
    actual = {
        "seq": record.seq, "supplier_name": record.supplier_name, "cnpj": record.cnpj,
        "total": str(record.total), "totals_match": record.totals_match,
        "modality": record.modality, "tender_number": record.tender_number,
        "process_number": record.process_number, "object": record.object, "buyer": record.buyer,
        "act_date": record.act_date.isoformat() if record.act_date else None,
        "price_registration": record.price_registration,
    }
    for field, value in header.items():
        assert actual[field] == value, f"{file} record {seq}, {field}: expected {value!r}, got {actual[field]!r}"

    got_items = [[i.lot, i.item, str(i.quantity), i.brand, str(i.unit_price), str(i.total)] for i in record.items]
    assert len(got_items) == len(expected["items"]), f"{file} record {seq}: item count"
    for n, (want, got) in enumerate(zip(expected["items"], got_items)):
        assert got == want, f"{file} record {seq}, item {n + 1}: expected {want}, got {got}"


class FakeCursor:
    def __init__(self, log):
        self.log = log

    def executemany(self, sql, rows):
        self.log.append(("many", " ".join(sql.split()), list(rows)))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConn:
    """Records what insert_awards sends; every INSERT ... RETURNING id gets the next id."""

    def __init__(self):
        self.log = []
        self._next_id = 0

    def execute(self, sql, params):
        self.log.append(("one", " ".join(sql.split()), params))
        self._next_id += 1
        return SimpleNamespace(fetchone=lambda: (self._next_id,))

    def cursor(self):
        return FakeCursor(self.log)


def test_insert_awards_sends_each_award_and_its_items():
    from rag import db

    lines = (FIXTURES / "76903-22-pregao-0112-remanescente.txt").read_text(encoding="utf-8").splitlines()
    _, tables = restructure_awards(lines)
    records = extract_awards(tables).records
    conn = FakeConn()

    db.insert_awards(conn, "76903", 5, records)

    kind, sql, award_params = conn.log[0]
    assert kind == "one" and sql.startswith("INSERT INTO awards")
    assert award_params[:4] == (5, "76903", 0, "Pregão Eletrônico")
    assert award_params[9] is True  # price_registration
    assert award_params[10:] == (
        "E ANTONINI COMERCIO E SERVICOS LTDA", "58545693000188", Decimal("10475.00"), True,
    )
    kind, sql, item_rows = conn.log[1]
    assert kind == "many" and sql.startswith("INSERT INTO award_items")
    assert item_rows == [(1, 0, 1, 1, Decimal("25.0000"), "METALCASTY", Decimal("419.0000"), Decimal("10475.00"))]


def test_insert_awards_with_no_records_sends_nothing():
    from rag import db

    conn = FakeConn()
    db.insert_awards(conn, "76903", 5, [])
    assert conn.log == []

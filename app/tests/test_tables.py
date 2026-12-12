from decimal import Decimal

from langchain_core.embeddings import Embeddings

from sentinela.config import Settings
from sentinela.embeddings import OpenRouterEmbeddings
from sentinela.ingestion.chunking import ChunkingConfig, chunk_act
from sentinela.ingestion.tables import format_money, parse_award_tables, parse_money, restructure_awards

HEADER = "LOTE | ITEM | QTDE | MARCA | VALOR UNITÁRIO | TOTAL DO LOTE"
BEFORE = [
    "EDITAL DE ADJUDICAÇÃO",
    "Pregão Eletrônico nº 0127/2026 - Processo nº 123742/2026",
    "Objeto: Registro de preços para aquisição de hortifruti.",
]
AFTER = ["Lotes frustrados por não restar licitante(s) classificado(s): 8", "Ribeirão Preto, 09 de Novembro de 2026.", "FULANO DE TAL"]

# Supplier footer with "VALOR EMPRESA" and the total merged into other lines.
MERGED = [
    HEADER,
    "4 | 4 | 10.600,0000 | 2,0600 | 21.836,00",
    "5 | 5 | 14.625,0000 | 2,1800 | 31.882,50",
    "ALFA COMERCIAL AGRICOLA LTDA",
    "CNPJ: 26.348.501/0001-57 - Inscrição Estadual: 141.348.651.118 | VALOR EMPRESA",
    "AVENIDA UM, 1248 - Bairro: CENTRO | R$ 53.718,50",
    "CEP: 05305-002 - SÃO PAULO - SP",
]
# Footer on separate lines, with the "CNP:" typo seen in a real edition.
SEPARATE = [
    HEADER,
    "22 | 22 | 7.386,0000 | MARCA X | 7,9700 | 58.866,42",
    "BETA ALIMENTOS LTDA - EPP",
    "VALOR EMPRESA",
    "CNP: 13.780.677/0001-31 Inscrição Estadual: 639.072.833.110",
    "R$ 58.866,42",
    "RUA DOIS, 760 - Bairro: JARDIM - CEP: 13876-830 - SÃO JOÃO DA BOA VISTA - SP",
]
# CEP on the address line, followed by a lone city line.
CITY_LINE = [
    HEADER,
    "1 | 1 | 1.000,0000 | 2.525,7273 | 2.525.727,30",
    "GAMA SERVICOS LTDA",
    "CNPJ: 27.162.489/0001-54 - Inscrição Estadual: 645.827.460.118 | VALOR EMPRESA",
    "RUA TRES, 481 - Bairro: SATELITE - CEP: 12230-730 | R$ 2.525.727,30",
    "SÃO JOSÉ DOS CAMPOS - SP",
]
ACT = [*BEFORE, *MERGED, *SEPARATE, *CITY_LINE, *AFTER]


def test_money_round_trip():
    assert parse_money("2.525.727,30") == Decimal("2525727.30")
    assert format_money(Decimal("2525727.30")) == "2.525.727,30"
    assert format_money(Decimal("516.4")) == "516,40"


def test_blocks_get_name_cnpj_total_and_rows():
    tables = parse_award_tables(ACT)
    assert tables is not None
    assert [(b.name, b.cnpj, b.total, len(b.rows)) for b in tables.blocks] == [
        ("ALFA COMERCIAL AGRICOLA LTDA", "26.348.501/0001-57", Decimal("53718.50"), 2),
        ("BETA ALIMENTOS LTDA - EPP", "13.780.677/0001-31", Decimal("58866.42"), 1),
        ("GAMA SERVICOS LTDA", "27.162.489/0001-54", Decimal("2525727.30"), 1),
    ]
    assert tables.before == BEFORE
    assert tables.after == AFTER


def test_address_keeps_the_city_line_and_drops_labels():
    blocks = parse_award_tables(ACT).blocks
    assert blocks[0].address == ["AVENIDA UM, 1248 - Bairro: CENTRO", "CEP: 05305-002 - SÃO PAULO - SP"]
    assert blocks[2].address == ["RUA TRES, 481 - Bairro: SATELITE - CEP: 12230-730", "SÃO JOSÉ DOS CAMPOS - SP"]


def test_row_totals_match_valor_empresa():
    assert all(b.totals_match for b in parse_award_tables(ACT).blocks)


def test_mismatch_is_detected():
    wrong = [*MERGED[:5], "AVENIDA UM, 1248 | R$ 99,00", MERGED[6]]
    block = parse_award_tables(wrong).blocks[0]
    assert block.rows_total == Decimal("53718.50")
    assert not block.totals_match


def test_restructured_act_puts_each_supplier_above_its_rows():
    lines, tables = restructure_awards(ACT)
    assert len(tables.blocks) == 3
    assert lines[: len(BEFORE)] == BEFORE
    assert lines[-len(AFTER) :] == AFTER
    first = lines.index("Fornecedor: ALFA COMERCIAL AGRICOLA LTDA | CNPJ 26.348.501/0001-57 | Valor empresa: R$ 53.718,50")
    assert lines[first + 1] == "Endereço: AVENIDA UM, 1248 - Bairro: CENTRO - CEP: 05305-002 - SÃO PAULO - SP"
    assert lines[first + 2] == HEADER
    assert lines[first + 3].startswith("4 | 4 |")
    assert sum(" | " in line and line[0].isdigit() for line in lines) == 4  # every row kept


def test_acts_without_award_tables_are_unchanged():
    lines = ["PORTARIA Nº 1", "Nomeia fulano."]
    assert restructure_awards(lines) == (lines, None)


def test_block_without_cnpj_leaves_the_act_unchanged():
    broken = [*BEFORE, HEADER, "1 | 1 | 1,0000 | 1,0000 | 1,00", "ALGUMA EMPRESA", "R$ 1,00"]
    assert restructure_awards(broken) == (broken, None)


class Zero(Embeddings):
    def embed_documents(self, texts):
        return [[1.0] * 1024 for _ in texts]

    def embed_query(self, text):
        return [1.0] * 1024


def test_long_block_is_split_with_supplier_and_header_in_every_piece():
    rows = [f"{i} | {i} | 1,0000 | 10,0000 | 10,00" for i in range(1, 301)]
    footer = ["DELTA LTDA", "CNPJ: 11.222.333/0001-81 | VALOR EMPRESA", "RUA X | R$ 3.000,00", "CEP: 14000-000"]
    lines, tables = restructure_awards([*BEFORE, HEADER, *rows, *footer, *AFTER])
    assert tables and tables.blocks[0].totals_match

    emb = OpenRouterEmbeddings(Settings(embedding_dim=1024), inner=Zero())
    chunks = chunk_act(lines, emb, ChunkingConfig(max_single_chunk=200, max_chunk=2_000))
    def rows_in(chunk: str) -> int:
        return sum(line.endswith("| 10,00") for line in chunk.splitlines())

    table_chunks = [c for c in chunks if rows_in(c)]

    assert len(table_chunks) > 1
    for chunk in table_chunks:
        assert "Fornecedor: DELTA LTDA" in chunk
        assert HEADER in chunk
        assert len(chunk) <= 1_000
    assert "Endereço:" in table_chunks[0]
    assert sum(rows_in(c) for c in table_chunks) == 300

from datetime import date

from sentinela.rag.retrieval import GAP, Hit, act_header, build_source_text, group_by_act, rrf


def test_rrf_rewards_items_found_by_both_rankings():
    fused = [item for item, _ in rrf(["a", "b", "c"], ["c", "d"])]
    assert fused[0] == "c"  # in both lists
    assert set(fused) == {"a", "b", "c", "d"}
    assert fused.index("a") < fused.index("d")  # rank 1 beats rank 2


def test_rrf_scores_use_ranks():
    scores = dict(rrf(["a", "b"], ["b", "a"], k=60))
    assert scores["a"] == scores["b"] == 1 / 61 + 1 / 62


AWARD = "\n".join(
    [
        "EDITAL DE ADJUDICAÇÃO",
        "Pregão Eletrônico nº 0127/2026",
        "Objeto: hortifruti para a Educação.",
        "Fornecedor: ALFA LTDA | CNPJ 1 | Valor empresa: R$ 10,00",
        "1 | 1 | 1,0000 | 10,0000 | 10,00",
        "Fornecedor: BETA LTDA | CNPJ 2 | Valor empresa: R$ 20,00",
        "2 | 2 | 1,0000 | 20,0000 | 20,00",
    ]
    + ["x" * 100] * 40  # make it a big act
)


def test_award_header_stops_at_first_supplier():
    assert act_header(AWARD) == "EDITAL DE ADJUDICAÇÃO\nPregão Eletrônico nº 0127/2026\nObjeto: hortifruti para a Educação."


def test_header_of_other_acts_is_capped():
    long_act = "LEI Nº 1\n" + "\n".join(f"Art. {i}º texto longo da lei." * 3 for i in range(100))
    header = act_header(long_act)
    assert header.startswith("LEI Nº 1") and len(header) <= 600


def test_small_act_is_sent_whole():
    text, whole = build_source_text("PORTARIA Nº 1\nNomeia fulano.", {0: "PORTARIA Nº 1"})
    assert whole and text == "PORTARIA Nº 1\nNomeia fulano."


def test_big_act_gets_header_supplier_list_and_gaps():
    text, whole = build_source_text(AWARD, {3: "chunk três", 1: "chunk um"}, n_chunks=6)
    assert not whole
    lines = text.splitlines()
    assert lines[0] == "EDITAL DE ADJUDICAÇÃO"
    assert "Fornecedor: BETA LTDA | CNPJ 2 | Valor empresa: R$ 20,00" in lines  # full supplier list
    # header, list, gap, chunk 1, gap (2 missing), chunk 3, gap (4-5 missing)
    tail = lines[lines.index(GAP) :]
    assert tail == [GAP, "chunk um", GAP, "chunk três", GAP]


def test_first_chunk_replaces_the_header():
    text, _ = build_source_text(AWARD, {0: "EDITAL DE ADJUDICAÇÃO (chunk 0)", 1: "chunk um"}, n_chunks=2)
    assert text.count("EDITAL DE ADJUDICAÇÃO") == 1 + 0  # only chunk 0's copy; no extra header
    assert not text.endswith(GAP)  # last chunk of the act was shown


def hit(chunk_id, act_id, seq):
    return Hit(chunk_id, 0.1, act_id, seq, "edital", f"ATO {act_id}", None, date(2026, 11, 10), "12.518", 1, f"act {act_id} chunk {seq}")


class FakeConn:
    def __init__(self, acts):
        self.acts = acts  # act_id -> (content, n_chunks)

    def execute(self, sql, params):
        ids = params[0]
        rows = [(i, *self.acts[i]) for i in ids]
        return type("Result", (), {"fetchall": lambda self: rows})()


def test_group_by_act_keeps_best_hit_order_and_merges_chunks():
    conn = FakeConn({7: ("small act seven", 1), 9: (AWARD, 6)})
    sources = group_by_act(conn, [hit(1, 9, 3), hit(2, 7, 0), hit(3, 9, 1)])
    assert [s.act_id for s in sources] == [9, 7]
    assert sources[0].chunk_seqs == [1, 3] and not sources[0].whole_act
    assert sources[1].text == "small act seven" and sources[1].whole_act


def test_topic_filter_reaches_the_vector_query_and_the_keyword_index(monkeypatch):
    from sentinela.rag import retrieval

    seen = {}

    class Conn:
        def execute(self, sql, params=None):
            seen.setdefault("vector", (sql, params))
            return type("R", (), {"fetchall": lambda self: []})()

    class Index:
        docs = []
        build_seconds = None

        def search(self, question, k, **kwargs):
            seen["keyword"] = kwargs
            return []

    class Embeddings:
        model = "fake"

        def embed_array(self, texts):
            return [[0.0] * 3]

    monkeypatch.setattr(retrieval, "get_index", lambda conn: Index())
    retrieval.search(Conn(), Embeddings(), "água", 5, mode="hybrid", topic="water-sanitation")
    sql, params = seen["vector"]
    assert "a.topics @> ARRAY[%(topic)s]::text[]" in sql
    assert params["topic"] == "water-sanitation"
    assert seen["keyword"]["topic"] == "water-sanitation"

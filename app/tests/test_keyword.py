from datetime import date

from sentinela.rag.keyword import KeywordIndex, _Doc, tokenize


def test_accents_and_inflections_match():
    assert tokenize("licitação") == tokenize("licitacao") == tokenize("Licitações")
    assert tokenize("áreas verdes") == tokenize("areas verdes")


def test_stop_words_are_dropped():
    assert tokenize("o que é a licitação de uma escola") == tokenize("licitação escola")


def test_ids_are_kept_whole_and_as_digits():
    tokens = tokenize("Pregão nº 0211/2026, CNPJ 41.992.588/0001-94")
    assert "0211/2026" in tokens and "02112026" in tokens
    assert "41.992.588/0001-94" in tokens and "41992588000194" in tokens
    # typed without punctuation it still matches the digits form
    assert "41992588000194" in tokenize("cnpj 41992588000194")


def make_index(texts, act_types=None, dates=None, topics=None):
    n = len(texts)
    docs = [
        _Doc(i + 1, (act_types or ["extrato"] * n)[i], (dates or [date(2026, 11, 10)] * n)[i],
             frozenset((topics or [()] * n)[i]))
        for i in range(n)
    ]
    return KeywordIndex(docs, [tokenize(t) for t in texts], fingerprint=(n, n))


COMMON = "Prefeitura Municipal de Ribeirão Preto, Secretaria Municipal de Administração, contrato municipal."


def test_rare_id_beats_common_words():
    index = make_index([COMMON, COMMON + " Contrato nº 1490/2026 com a empresa X.", COMMON * 3])
    results = index.search("contrato municipal 1490/2026 prefeitura", k=3)
    assert results[0][0] == 2


def test_only_chunks_sharing_a_term_are_returned():
    index = make_index(["água e esgoto", "escola municipal"])
    assert [cid for cid, _ in index.search("agua")] == [1]
    assert index.search("metrô") == []


def test_filters_by_act_type_and_date():
    index = make_index(
        ["pregão de hortifruti", "pregão de hortifruti", "pregão de hortifruti"],
        act_types=["edital", "extrato", "edital"],
        dates=[date(2026, 11, 9), date(2026, 11, 10), date(2026, 11, 13)],
    )
    assert [c for c, _ in index.search("hortifruti", act_type="edital")] == [1, 3]
    assert [c for c, _ in index.search("hortifruti", since=date(2026, 11, 10))] == [2, 3]
    assert [c for c, _ in index.search("hortifruti", until=date(2026, 11, 9))] == [1]


def test_filters_by_topic_and_skips_unclassified_chunks():
    index = make_index(
        ["pregão de hortifruti", "pregão de hortifruti", "pregão de hortifruti"],
        topics=[("education", "procurement-contracts"), ("health",), ()],
    )
    assert [c for c, _ in index.search("hortifruti", topic="education")] == [1]
    assert [c for c, _ in index.search("hortifruti", topic="health")] == [2]
    assert [c for c, _ in index.search("hortifruti", topic="mobility")] == []
    assert [c for c, _ in index.search("hortifruti")] == [1, 2, 3]

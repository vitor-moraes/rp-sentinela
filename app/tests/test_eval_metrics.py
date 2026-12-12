from sentinela.evaluation.run import ranking_metrics, retrieval_config


def row(rank, answerable=True, n=5):
    return {"answerable": answerable, "expected_act_rank": rank, "n_sources": n}


def test_ranks_1_4_and_missing_give_hit_at_1_and_mrr():
    metrics = ranking_metrics([row(1), row(4), row(None)])
    assert metrics["hit_at_1"] == "1/3"
    assert metrics["mrr"] == 0.417


def test_unanswerable_questions_count_only_in_acts_per_question():
    metrics = ranking_metrics([row(1, n=2), row(None, answerable=False, n=8)])
    assert metrics["hit_at_1"] == "1/1"
    assert metrics["mrr"] == 1.0
    assert metrics["acts_per_question"] == 5.0


def test_config_records_reranking_only_when_on():
    off = retrieval_config(8, "hybrid", False, 3)
    assert off["rerank_enabled"] is False and off["rerank_top_n"] is None and off["rerank_model"] is None
    on = retrieval_config(8, "hybrid", True, 2)
    assert on["rerank_enabled"] is True and on["rerank_top_n"] == 2
    assert on["rerank_candidates"] == 30 and on["rerank_model"]

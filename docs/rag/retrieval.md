# Asking questions and retrieval

## Ask a question

```bash
make ask q="Quem foi nomeado Gerente de Gestão Democrática da Secretaria de Educação?"
```

`CHAT_MODEL` answers using only what retrieval finds, citing it as `[1]`, `[2]`… The sources are listed below the answer, with `*` on the ones it cited. If they don't hold the answer, it replies *"I could not find this information in the available sources."* Answers are written in English. The last lines show the tokens, the cost in USD and the trace id ([observability](../observability.md)).

## How retrieval works

Retrieval searches small pieces (chunks), but the answer model sees whole acts:

- **Hit**: one chunk returned by search. Search works best on small pieces.
- **Source**: one act, built from its hits, as shown to the answer model. A small act (up to 3,000 characters) is sent whole. A big act is sent as its header (title, number, object), the list of all its suppliers if it is a tender award, and the matched chunks, with `[...]` wherever text was left out. That way the model always knows which act a piece belongs to.

Search is **hybrid** by default. Two searches run and their rankings are merged:

| Search | How | Good at |
|--------|-----|---------|
| Semantic | pgvector, cosine distance between the question's embedding and each chunk's | Same meaning with different words ("roçada de gramados" ≈ "manutenção de áreas verdes") |
| Keyword | BM25 (`rank_bm25`) over all chunks, built in memory from the database and rebuilt after each ingest | Exact terms: CNPJs, "Pregão nº 0211/2026", contract numbers, supplier names |

Keyword matching ignores accents and word endings ("licitacao" = "licitação" = "licitações"). IDs match with or without punctuation. The two rankings are merged with Reciprocal Rank Fusion: each chunk scores `1/(60 + rank)` in each list. The top `k=8` chunks are kept and grouped into acts.

Options: `make ask q="..." k=12 mode=vector`. `mode=vector` turns keyword search off, which is useful for comparing.

### Reranking

Reranking is on by default (`RERANK_ENABLED=true`). Retrieval then works in three steps:

1. The hybrid search takes a wider set of candidates: `RERANK_CANDIDATES` chunks (30) instead of `k`.
2. A rerank model scores each chunk against the question. It runs through OpenRouter (`POST /rerank`), with the same API key as the other models. Chunks after an act's first are scored with the act's title in front, so the model knows which act they belong to.
3. Chunks are grouped into acts, each act ranked by its best chunk, and only the first `RERANK_TOP_N` acts (3) are sent to the answer model.

If the rerank call fails (or there is no API key), the question is still answered: retrieval keeps the search order, cuts it to `RERANK_TOP_N` acts, and logs a warning.

```bash
make ask q="Qual empresa tem o CNPJ 41.992.588/0001-94?" rerank=1 top=3
```

The settings are `RERANK_ENABLED`, `RERANK_MODEL` (`cohere/rerank-5-fast`), `RERANK_CANDIDATES` and `RERANK_TOP_N`. `rerank=0` (or `rerank=1`) and `top=` on `make ask` and `make eval` override them for one run. The comparison that chose these values is in [evaluation](evaluation.md#reranking-results).

## Debug one question step by step

To debug one question step by step, use the notebook `app/quality_checks/rag_debug.ipynb` (kernel: `app/.venv`). Set `QUESTION`, or `QUESTION_ID` to load one from `app/evals/questions.yaml`, then run the cells in order:

1. **Retrieval:** vector hits, BM25 tokens and hits, and the fused ranking with each chunk's rank in both lists (`MODE` sets the search type).
2. **Sources:** the hits grouped into acts, exactly as the answer model sees them, and whether the expected act was found.
3. **Generation:** the prompt size (`SHOW_PROMPT` prints it), the answer, its citations and token usage.
4. **Metrics:** context relevance, groundedness and answer relevance, with the judge's reasons.
5. **Trace:** the question's trace id, its total cost, and a link to open the trace in Grafana ([observability](../observability.md)).

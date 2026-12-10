# Asking questions and retrieval

## Ask a question

```bash
make ask q="Quem foi nomeado Gerente de Gestão Democrática da Secretaria de Educação?"
```

`CHAT_MODEL` answers using only what retrieval finds, citing it as `[1]`, `[2]`… The sources are listed below the answer, with `*` on the ones it cited. If they don't hold the answer, it replies *"Não encontrei essa informação nas fontes disponíveis."* The last lines show the tokens, the cost in USD and the trace id ([observability](../observability.md)).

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

## Debug one question step by step

To debug one question step by step, use the notebook `app/quality_checks/rag_debug.ipynb` (kernel: `app/.venv`). Set `QUESTION`, or `QUESTION_ID` to load one from `app/evals/questions.yaml`, then run the cells in order:

1. **Retrieval:** vector hits, BM25 tokens and hits, and the fused ranking with each chunk's rank in both lists (`MODE` sets the search type).
2. **Sources:** the hits grouped into acts, exactly as the answer model sees them, and whether the expected act was found.
3. **Generation:** the prompt size (`SHOW_PROMPT` prints it), the answer, its citations and token usage.
4. **Metrics:** context relevance, groundedness and answer relevance, with the judge's reasons.
5. **Trace:** the question's trace id, its total cost, and a link to open the trace in Grafana ([observability](../observability.md)).

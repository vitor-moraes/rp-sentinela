# Design

## Context

See proposal.md for the motivation. Today `retrieval.retrieve` runs `search` (vector or hybrid with RRF over `CANDIDATES = 30` chunks from each side, cut to `k`), then `group_by_act` builds one `Source` per act in the order of each act's best hit. `answer.ask` and `evaluation.run` pass `k` and `mode`. The eval already computes `expected_act_rank` per question. 

## Goals / Non-Goals

**Goals:**
- Rerank and cut behind a switch, so the current behavior stays the default until the numbers say otherwise.
- Make the comparison cheap to repeat: one `make eval` per configuration, metrics that separate order from list length.

**Non-Goals:**
- Choosing the default in this design. The experiment does that (task group 4). Decided after it: on by default, `top_n=3`, `cohere/rerank-5-fast` (results in `docs/rag/evaluation.md`).
- Reranking inside the MCP server. It will reuse `retrieve`, so it gets whatever is configured.

## Decisions

### Rerank chunks, then group into acts

The rerank model scores (question, chunk) pairs. Chunks are short (most under 1,000 characters), and grouping keeps working as today: an act's score is its best chunk's score, and its source is built from its reranked chunks by the existing `build_source_text`.

Alternative: rerank whole act sources. The 32k context would fit them, but chunk scores keep the act's matched pieces for `build_source_text` and cost less; acts are then ranked by their best chunk.

### Wider candidates, then cut by acts

With reranking on, `search` returns `rerank_candidates` chunks (default 30) instead of `k`, using the current hybrid fusion. After grouping, only the first `top_n` acts are kept (default 3). `k` keeps its meaning only when reranking is off.

### Model: a rerank model through OpenRouter

The project already calls OpenRouter for embeddings and answers, and running a model locally was ruled out. OpenRouter serves rerank models at `POST /api/v1/rerank` (`model`, `query`, `documents` → one `relevance_score` per document `index`, plus `usage.cost`).

Default `cohere/rerank-5-fast`: multilingual, 32k context, US$ 0.02 per million input tokens, so about US$ 0.0002 for 30 chunks. Alternatives on the same endpoint: `cohere/rerank-5-pro` (2.5x the price) and `qwen/qwen3-reranker-8b` (strong multilingual results, 10x the price). Cohere was chosen; the others can be tried by setting `RERANK_MODEL`.

`rerank.py` has a small `Reranker` protocol (`score(question, texts) -> list[float]`) and `OpenRouterReranker`, so tests use a fake scorer and a fake HTTP session. Each call gets a `rerank <model>` span with `record_model_call`, so its cost adds to the question's total like embeddings and chat. A response missing any document's score raises, which triggers the fallback.

### Fallback on failure

If the API key is missing or the call fails, retrieval keeps the hybrid order, cuts to `top_n` acts, logs a warning and marks the rerank span as an error. An answer is never blocked by the reranker.

### Settings and commands

`config.Settings`: `rerank_enabled: bool = False`, `rerank_model`, `rerank_candidates: int = 30`, `rerank_top_n: int = 3`. `make ask` and `make eval` accept `rerank=1` and `top=N`, passed as `--rerank` / `--top` to the CLIs, which override settings for that run.

### Evaluation metrics

`evaluation.run` adds to the summary `hit_at_1`, `mrr` (0 for not found) and `acts_per_question`, computed from `expected_act_rank` and the number of sources, so no extra judge calls. The report's `config` records `rerank_enabled`, `rerank_model`, `rerank_candidates` and `rerank_top_n`. The terminal table gets the three new summary lines.

### Telemetry

- Span `rag.rerank` inside `rag.retrieve`, with `rag.rerank.model`, `rag.rerank.candidates`, `rag.rerank.acts_before`, `rag.rerank.acts_kept` and duration; marked as error on fallback.
- `rag.retrieve` gets `rag.rerank.enabled` and `rag.rerank.top_n`.
- No new metrics or dashboard panels: the comparison is done with eval reports, and latency is already on the question duration histogram.

No new table or migration.

## Risks / Trade-offs

- [The rerank model ranks Portuguese legal text poorly] → The experiment measures it against no rerank; it is kept only if it improves MRR without losing relevant acts.
- [Cut drops the second act of two-act questions (hortifruti, Santa Casa)] → `top_n` 2, 3 and 5 are all measured, and the relevant acts kept per question are compared with the run without reranking.
- [OpenRouter or the provider is down or slow] → Fallback to the search order cut to `top_n`, with a 30-second timeout; the answer still comes.
- [Question and chunk text go to another provider] → Gazette text is public, and the same text already goes to OpenRouter for embeddings and answers.
- [14 questions are a small set] → Differences of one question are noise; the docs say so next to the results.

## Migration Plan

1. No new dependency.
2. Nothing changes until `RERANK_ENABLED=true` or `rerank=1` is passed.
3. Rollback: turn the setting off.

# Design

## Context

See proposal.md for the motivation. Today `retrieval.retrieve` runs `search` (vector or hybrid with RRF over `CANDIDATES = 30` chunks from each side, cut to `k`), then `group_by_act` builds one `Source` per act in the order of each act's best hit. `answer.ask` and `evaluation.run` pass `k` and `mode`. The eval already computes `expected_act_rank` per question. The machine running the stack has 6 CPUs, no GPU and about 3 GB of free memory with Postgres and Grafana up.

## Goals / Non-Goals

**Goals:**
- Rerank and cut behind a switch, so the current behavior stays the default until the numbers say otherwise.
- Make the comparison cheap to repeat: one `make eval` per configuration, metrics that separate order from list length.

**Non-Goals:**
- Choosing the default in this design. The experiment does that (task group 4).
- Reranking inside the MCP server. It will reuse `retrieve`, so it gets whatever is configured.

## Decisions

### Rerank chunks, then group into acts

The cross-encoder scores (question, chunk) pairs. Chunks are short (most under 1,000 characters), so they fit the model's input without truncation, and grouping keeps working as today: an act's score is its best chunk's score, and its source is built from its reranked chunks by the existing `build_source_text`.

Alternative: rerank whole act sources. Rejected for now: big act sources reach 3,000 characters plus headers and would be truncated by a small cross-encoder, which hurts exactly the long award and contract acts.

### Wider candidates, then cut by acts

With reranking on, `search` returns `rerank_candidates` chunks (default 30) instead of `k`, using the current hybrid fusion. After grouping, only the first `top_n` acts are kept (default 3). `k` keeps its meaning only when reranking is off.

### Model: small multilingual cross-encoder, local, on CPU

Default `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`: multilingual (trained on mMARCO, which includes Portuguese), 118M parameters, about 470 MB, fast enough on CPU for 30 pairs per question. `BAAI/bge-reranker-v2-m3` (568M, about 2.2 GB) is likely stronger but tight on the 3 GB free; it can be tried in the experiment by setting `RERANK_MODEL`, not required.

Loaded once per process with `sentence-transformers` `CrossEncoder`, behind a small `Reranker` protocol (`score(question, texts) -> list[float]`) so tests use a fake scorer and a hosted API could be added later without touching retrieval.

`torch` is installed from the CPU-only PyTorch index (`[tool.uv.sources]` in `pyproject.toml`) to avoid the multi-GB CUDA build.

### Fallback on failure

If loading or scoring fails, retrieval keeps the hybrid order, cuts to `top_n` acts, logs a warning and marks the rerank span as an error. An answer is never blocked by the reranker.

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

- [The small model ranks Portuguese legal text poorly] → The experiment measures it against no rerank; if it does not beat the baseline on MRR without losing recall, the default stays off and a hosted reranker or `bge-reranker-v2-m3` is the next step.
- [Cut drops the second act of two-act questions (hortifruti, Santa Casa)] → `top_n` 2, 3 and 5 are all measured; `expected_act_found` and the judge's context relevance show the loss.
- [First call downloads the model] → Documented; the download happens once and is cached in the Hugging Face cache directory.
- [14 questions are a small set] → Differences of one question are noise; the docs say so next to the results, and the default is chosen only on a clear difference.
- [Memory with the stack running] → The small model fits; `bge-reranker-v2-m3` is optional.

## Migration Plan

1. `make install` picks up `sentence-transformers` and CPU `torch`.
2. Nothing changes until `RERANK_ENABLED=true` or `rerank=1` is passed.
3. Rollback: turn the setting off; to remove entirely, revert the dependency and the module.

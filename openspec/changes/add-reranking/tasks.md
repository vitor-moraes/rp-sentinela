# Tasks

## 1. Ranking metrics in the evaluation

- [x] 1.1 Add `hit_at_1`, `mrr` (0 when not retrieved) and `acts_per_question` to the summary in `app/src/rag/evaluation/run.py`, and print them in the terminal table; verify with a unit test that ranks 1, 4 and not-found give hit@1 1/3 and MRR 0.417
- [x] 1.2 Record `k`, mode and the reranking settings in the report's `config`; verify with a unit test on the config builder
- [x] 1.3 Document the new metrics in `docs/rag/evaluation.md`; verify the definitions match the spec scenarios

## 2. Reranker

- [x] 2.1 Confirm OpenRouter's rerank endpoint and pick the model (no new dependency); verify one call to `POST /api/v1/rerank` returns a score per document and a cost
- [x] 2.2 Add `app/src/rag/rerank.py` with a `Reranker` protocol, `OpenRouterReranker` (traced, cost recorded) and a loader that returns `None` without an API key; verify unit tests in `app/tests/test_rerank.py` with a fake scorer and a fake HTTP session (score order, incomplete response, no key)
- [x] 2.3 Add `rerank_enabled`, `rerank_model`, `rerank_candidates` and `rerank_top_n` to `app/src/rag/config.py` and `.env.example`; verify defaults keep reranking off

## 3. Reranking in retrieval

- [x] 3.1 In `retrieval.retrieve`, when reranking is on: search `rerank_candidates` chunks, score them, group by act by best score, keep `top_n` acts; verify in `app/tests/test_retrieval.py` with a fake scorer that a 5th-place act moves to the top, that fewer acts than `top_n` are all kept, and that no candidates means no scorer call
- [x] 3.2 Keep retrieval unchanged when reranking is off; verify an existing-behavior test still passes and a new test compares the off path with the previous output
- [x] 3.3 Fall back to hybrid order cut to `top_n` when the reranker fails; verify with a failing fake scorer that sources are returned and a warning is logged
- [x] 3.4 Add the `rag.rerank` span and the `rag.retrieve` attributes; verify in `app/tests/test_telemetry.py` with the in-memory exporter
- [x] 3.5 Add `--rerank` and `--top` to `rag.answer` and `rag.evaluation.run`, and `rerank=` / `top=` to `make ask` and `make eval`; verify `make ask q="..." rerank=1 top=3` answers and `make` lists the new arguments
- [x] 3.6 Document reranking in `docs/rag/retrieval.md`, the arguments in `docs/commands.md` and the span in `docs/observability.md`; verify the documented commands run as written

## 4. Experiment and default

- [x] 4.1 Run `make eval` with reranking off (`k=8`) and with `rerank=1 top=2`, `top=3` and `top=5`; verify four reports exist with their configuration recorded
- [x] 4.2 Add a results table to `docs/rag/evaluation.md` (context relevance, groundedness, answer relevance, expected act found, hit@1, MRR, acts per question, cost, seconds per question) with a note on the size of the question set; verify the numbers match the reports
- [x] 4.3 Present the results and a recommended default to the user and wait for a decision; then set the chosen default in `config.py` and `.env.example`, and verify `make test` passes

## Workflow follow-up

- Propose one commit per task group and wait for approval.
- Archive the change after the default is decided, then continue with `add-gazette-mcp`.

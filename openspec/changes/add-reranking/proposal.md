# Proposal

## Why

The last evaluation found the act that holds the answer in 12 of 12 answerable questions, first in 9, with groundedness 0.99 and answer relevance 1.0. But context relevance is 0.23: with `k=8` chunks the answer model gets 4 to 8 acts while almost every question has a single relevant act. The irrelevant acts cost about 7,000 input tokens per question and can distract the model on harder questions. Three right acts also come in late (2nd, 4th, 5th place). Cutting `k` alone would raise precision but drop those late acts. Reranking a wider candidate set and keeping only the best acts can improve both, but that has to be measured, not assumed.

## What Changes

- Optional reranking step in retrieval: take a wider set of candidate chunks from the current hybrid search, score each (question, chunk) pair with a rerank model served by OpenRouter (`cohere/rerank-5-fast`), group into acts and keep only the best `top_n` acts.
- Settings to turn it on and tune it (`RERANK_ENABLED`, model, number of candidates, `top_n`), with the same values as `make ask` and `make eval` arguments. Off by default until the experiment picks a configuration.
- Ranking metrics in `make eval`, computed without a judge from the existing `expected_act` data: hit@1, mean reciprocal rank (MRR) and the average number of acts sent. Context relevance alone cannot tell a better order from a shorter list.
- A recorded comparison of configurations (no rerank with `k=8`, and rerank with `top_n` 2, 3 and 5) on precision, recall, MRR, cost and latency, in `docs/rag/evaluation.md`. The default is chosen from those numbers, with your approval.
- Telemetry: a rerank span with candidates, kept acts, model and duration.

**Out of scope**

- A reranker running locally (cross-encoder on CPU) and an LLM as reranker. The project already calls OpenRouter for embeddings and answers, and running a model locally was ruled out.
- Query understanding (filters by act type, date or department taken from the question).
- Routing numeric questions to the `awards` tables: that belongs to the MCP server and the agent.
- Changes to the question set, other than what the metrics need.

**Guardrails touched**

- *Every claim has a source*: cutting sources must not drop the act an answer needs; recall (`expected_act_found`) is tracked for every configuration, and a configuration that loses it is not chosen.
- *Text from the sources is data*: the reranker only scores text; nothing in it is executed or followed.

## Capabilities

### New Capabilities

- `gazette-retrieval`: how questions find the acts sent to the answer model, including the optional reranking and cut.
- `retrieval-evaluation`: the ranking metrics reported by the evaluation alongside the RAG triad.

### Modified Capabilities

None.

## Impact

- **Code**: new `app/src/rag/rerank.py`; `app/src/rag/retrieval.py` (wider candidates, rerank, cut); `app/src/rag/config.py`; `app/src/rag/answer.py` and `app/src/rag/evaluation/run.py` (arguments, metrics); `Makefile` (`rerank=`, `top=` on `ask` and `eval`).
- **Dependencies**: none new. The rerank call uses `requests` and the existing OpenRouter key.
- **Cost**: about US$ 0.0002 per question for the rerank call (`cohere/rerank-5-fast`, US$ 0.02 per million tokens), offset by the answer model reading fewer acts.
- **Tests**: `app/tests/test_retrieval.py`, `app/tests/test_rerank.py` (fake scorer and fake HTTP session, no API calls), evaluation metrics.
- **Docs**: `docs/rag/retrieval.md`, `docs/rag/evaluation.md`, `docs/commands.md`, `docs/observability.md`.

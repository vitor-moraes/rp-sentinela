# Observability (traces, metrics, logs)

Every command sends OpenTelemetry data to the `otel` container started by `make up`. Open Grafana with `make grafana`.

| Signal | Stored in | What you use it for |
|--------|-----------|---------------------|
| **Traces** | Tempo | One question, step by step: what each step took, how many tokens, what it cost |
| **Metrics** | Prometheus | Numbers over many runs: p50/p95 latency, cost per question, tokens by model, eval scores |
| **Logs** | Loki | The usual log lines, tagged with the trace id, so you can jump between a trace and its logs |

## What one trace is

| Command | One trace per | Root span |
|---------|---------------|-----------|
| `make ask`, the notebook | question | `sentinela.ask` (`sentinela.notebook` in the notebook) |
| `make eval` | evaluation question; a run's questions share `eval.run_id` | `sentinela.eval.question` |
| `make ingest`, `make ingest-news` | ingested document: a gazette edition, or one news feed run | `ingest.document` |
| `make ingest-news` | one news article, under the run's `ingest.document` trace with `sentinela.source="news"` | `news.article` |
| `make ingest`, `make ingest-news` | one act or article labeled with topics | `sentinela.classify` |

A question's trace looks like this:

```
sentinela.ask                      mode, k, sources, cited, abstained, cost total, duration
├─ sentinela.retrieve
│  ├─ embeddings qwen/…      tokens, cost
│  ├─ sentinela.search.vector      hits, top score
│  ├─ sentinela.search.bm25        hits, index size, build time when rebuilt
│  ├─ sentinela.search.fuse        hits, chunk ids
│  ├─ sentinela.group_sources      sources, act ids, whole acts, characters sent (reranking off)
│  └─ sentinela.rerank             model, candidates, acts before and kept (reranking on)
│     └─ rerank cohere/…     cost
└─ chat anthropic/…          tokens, cost, finish reason
```

The topic filter is recorded on the retrieval span as `sentinela.filter.topic`. A call to the topics MCP server is a trace `mcp.tool <name>` with `mcp.server=topics`, and its result count is the acts plus the articles returned. A call to the gazette MCP server is a trace `mcp.tool <name>` (entrypoint `mcp-gazette`) with the arguments (`mcp.arg.*`), the number of results (`mcp.results`) and an error status when the call fails. `mcp.tool search_acts` holds the same `sentinela.retrieve` spans as above. See [mcp/gazette.md](mcp/gazette.md).

A call through the MCP gateway is a span `gateway.call` with the tool, the server, the outcome (`ok`, `error`, `invalid`, `unavailable`), whether it was retried and how many flags and redactions it had; starting a server is `gateway.start`. The counters `sentinela.gateway.calls` and `sentinela.gateway.flags` count them. See [mcp/gateway.md](mcp/gateway.md#tracing).

A question to the agents (`make agent`) is one trace `sentinela.agent` with `agent.plan`, one `agent.execute` per executor turn, `agent.replan` when a server went down, `agent.check`, the `gateway.call` spans and the model calls. The root span carries the planned steps, tool calls, refused calls, replans, unavailable servers, invalid citations and the cost. See [agents/README.md](agents/README.md#tracing).

An ingestion trace has the steps `download`, `parse`, `split_acts`, `prepare_acts` (supplier blocks, totals mismatches, CPFs masked) with the chunker's embedding calls, then `embed` (one `embeddings` span per batch) and `store`. An evaluation trace has the question's spans plus `sentinela.judge.context_relevance`, `sentinela.judge.groundedness` and `sentinela.judge.answer_relevance`, each with its score and the judge's `chat` span.

**Cost** comes from OpenRouter's response (`usage.cost`, in USD) for every chat, embedding and rerank call. The root span adds them up in `sentinela.cost_usd.total`. `make ask` prints it, and the eval report has it per question and in total.

## Open a trace

- `make ask` and the notebook print the trace id. In Grafana go to **Explore → Tempo**, and paste it.
- The eval report has a `trace_id` for each question, so a bad score leads straight to its trace.
- To search, use TraceQL in Explore → Tempo, for example:

| Find | TraceQL |
|------|---------|
| Every question of one eval run | `{span.eval.run_id = "fbcccfb28952"}` |
| Eval questions not fully grounded | `{span.eval.groundedness < 1.0}` (write `1.0`: an integer never matches a decimal attribute) |
| Slow or expensive questions | `{name = "sentinela.ask" && (span.sentinela.duration_s > 20 || span.sentinela.cost_usd.total > 0.1)}` |
| Failed ingestions | `{name = "ingest.document" && status = error}` |

## Dashboard

`make grafana` prints the link to the dashboard. The `source` filter at the top is `gazette` for now. It shows:

- **Questions:** count, p50 and p95 latency, and average cost per question. The targets are p95 ≤ 20 s and ≤ US$0.10 per question.
- **Model calls:** cost, p95 latency and tokens by model.
- **Evaluation:** average score by metric. Unanswerable questions count here, so answer relevance is lower than in the report. There is also the number of judgements and the cost of evaluation.
- **Ingestion:** documents by status, chunks stored, and p95 duration per document. "News articles by outcome" counts articles as `stored`, `skipped` or `failed`; a rising `failed` line means feed items are arriving in a shape the reader does not handle yet. The "Award acts by outcome" panel counts acts with an award table as `parsed` or `failed`; a rising `failed` line means the parser does not read a new table layout yet, and the log names the act and the reason. "Acts classified by outcome" counts acts as `classified` or `failed`, and "Acts by topic" counts the labels per topic. The "Award acts by outcome" panel counts acts with an award table as `parsed` or `failed`; a rising `failed` line means the parser does not read a new table layout yet, and the log names the act and the reason.
- **Recent traces:** click one to open it.

Each command is a short process with its own counters, so the panels add up each run's final value inside the selected time range. To see one eval run alone, narrow the time range to that run.

## Names, for adding new parts

Until 2026-12-12 the prefix was `rag.` (and the dashboard metrics were `rag_*`). Data recorded before the rename keeps those names and no longer shows on the dashboard; the queries here use the current names.

- **Spans:** `sentinela.<step>` for our steps, `chat {model}` and `embeddings {model}` for model calls.
- **Attributes:**
  - `gen_ai.*`: the [OpenTelemetry GenAI conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/) (model, tokens);
  - `sentinela.*`: ours;
  - `eval.*`: evaluation;
  - `gazette.*`: the gazette's own IDs;
  - `gateway.*`: the MCP gateway (tool, server, outcome);
  - `agent.*`: the planner and executor agents, and their memory spans `agent.memory.recall` and `agent.memory.store`.
- **A new source** (e.g. news): open `telemetry.root_span("ingest.document", **{"sentinela.source": "news", "news.guid": ...})`, give its own steps their own spans (`fetch_feed`, `clean_html`), and reuse `embed` and `store`. Its metrics get `sentinela.source="news"`, and the dashboard's `source` filter picks it up.
- **Code:** everything goes through [app/src/sentinela/telemetry.py](../app/src/sentinela/telemetry.py):
  - `root_span` and `span` open spans;
  - `record_model_call` records a model call;
  - `setup` and `shutdown` are called once by each command.

## Digests

A digest run is several traces, one per step: `start`, `resume` (each review) and `unpublish`. All are root spans named `sentinela.digest`, with `digest.segment` and `digest.run_id`, so one run can be followed by filtering on its id. The attributes are listed in [agents/digests.md](agents/digests.md#tracing).

## Sampling

Every trace is kept today. Locally there are only tens of traces per run, and when debugging you want to see all of them.

In production, keep only the interesting traces with **tail sampling** in the OpenTelemetry Collector. The decision is made after a trace has finished, so it can look at the outcome. The policy:

1. every trace with an error;
2. questions slower than 20 s (`sentinela.duration_s`);
3. questions costing more than US$0.10 (`sentinela.cost_usd.total`);
4. evaluation questions with any score below 0.7 (`eval.*`);
5. 10% of everything else.

All those attributes are already on the root spans, so turning this on is only a change to the collector config. Metrics are never sampled, so latency and cost figures stay exact.

## Turn it off

- `TELEMETRY_ENABLED=false` in `.env`: no telemetry at all.
- `TELEMETRY_CAPTURE_CONTENT=false`: traces keep tokens, costs and IDs, but not the question and answer text.
- If the `otel` container is down, the commands still work and print one warning.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `telemetry off: no collector at http://localhost:4318` | The `otel` container is not running: `make up`. The command still works, without traces. |
| A trace or metric doesn't show up yet | Traces take a few seconds to be searchable in Tempo, and metrics are sent every 5 seconds. Refresh after a moment. |

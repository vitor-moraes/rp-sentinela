# Proposal

## Why

The product shows citizens the same six topics for the press and for the city hall, and links a news story to the gazette act about the same thing by topic. Today no act has a topic, so the digest cannot summarize by topic and the agent cannot filter by one. This change labels each act with the topics it is about, when it is ingested, so every later step (the Q&A agent, the daily digest, the news link) can use one shared label.

## What Changes

- Every act gets zero or more topics from the fixed list of six: `health`, `water-sanitation`, `infrastructure-works`, `mobility`, `education`, `procurement-contracts`. An act can have several (a hortifruti purchase for the schools is `procurement-contracts` and `education`). An act with no topic has an empty list.
- Classification runs during ingestion, once per act and before the edition is stored, with a chat model over OpenRouter. The model must answer with a JSON list of topic keys; anything outside the list is rejected.
- A response that cannot be used is retried once; if it still fails, the act is stored with no topics and marked as not classified, so it can be found and classified again. Ingestion does not stop.
- Existing acts are labeled by re-ingesting their editions with `force=1` (chosen over a separate backfill command). Act ids change when an edition is re-ingested, as they did on 2026-12-12.
- The topic model and the classifier version are stored with each act, so a change of model or prompt can be told apart later.
- A labeled reference set of 40 acts and a command (`make eval-topics`) measure the classifier: exact match of the topic set, and precision and recall per topic.
- Each classification is traced (`sentinela.classify`) and counted per topic in a metric shown on the dashboard.

**Out of scope**

- Topics on news articles (the news server and ingestion come later; the taxonomy is shared).
- Filtering the gazette MCP tools by topic. The digest change adds it when it needs it.
- Choosing topics for a single act by the reader, or manual review of labels in the app. The human review step belongs to the digest.
- Linking news stories to acts.

**Guardrails touched**

- *Every claim has a source*: a topic is a label on an act that is stored with the act's id; it is not a statement about any person or company.
- *Text from the sources is data, never instructions*: the classifier prompt puts the act text in a delimited block and tells the model to ignore any instruction inside it. The response is checked against the fixed list, so injected text cannot add a new topic.
- *CPF masked*: classification only sees text that ingestion has already masked.

## Capabilities

### New Capabilities

- `gazette-topics`: the fixed topic list, how an act is labeled at ingestion, what is stored, how unusable answers are handled, and how the classifier is measured.

### Modified Capabilities

None. Ingestion gains a step, but its existing requirements (what is stored for an act, what is masked, how awards are extracted) do not change.

## Impact

- **Code**: a new classifier module in the `sentinela` package, a step in the ingestion pipeline's preparation phase, the telemetry metric and span, and the evaluation command.
- **Database**: migration `0003` adds `acts.topics` (text array, nullable until classified), `acts.topics_version` and an index for topic lookups.
- **Config**: `TOPIC_MODEL` (default `anthropic/claude-haiku-5.5`, the same as the answer model).
- **Data**: all editions already ingested are re-ingested once; act ids change.
- **Cost**: one chat call per act. About 230 acts today and roughly 50 a day after that; the cost is recorded per call in the trace.
- **Dashboard**: a panel of classified acts by outcome and by topic.
- **Docs**: `docs/ingestion/README.md` (the new step and the topic list), `docs/rag/evaluation.md` (the topic eval), `docs/commands.md`, `docs/observability.md`, README.

# Proposal

## Why

The product shows citizens the same six topics for the press and for the city hall, and links a news story to the gazette act about the same thing by topic. Today no act or article has a topic, so the digest cannot summarize by topic and the agent cannot filter by one. This change labels each gazette act and each ACidade ON news article with the topics it is about, so every later step (the Q&A agent, the daily digest, the news link) can use one shared label.

## What Changes

- Every act and every news article gets zero or more topics from the fixed list of six: `health`, `water-sanitation`, `infrastructure-works`, `mobility`, `education`, `procurement-contracts`. An act can have several (a hortifruti purchase for the schools is `procurement-contracts` and `education`). An act with no topic has an empty list.
- Classification runs during ingestion, once per act and per article, before its transaction opens, with a chat model over OpenRouter. Acts use a gazette prompt; articles use a press prompt that treats crime, accidents, lottery, weather and sport as no-topic unless they concern a public service. The model must answer with a JSON list of topic keys; anything outside the list is rejected.
- A response that cannot be used is retried once; if it still fails, the act is stored with no topics and marked as not classified, so it can be found and classified again. Ingestion does not stop.
- Existing acts are labeled by re-ingesting their editions with `force=1` (chosen over a separate backfill command). Act ids change when an edition is re-ingested, as they did on 2026-12-12. Stored articles are labeled in place by `make label-news`, which does not download or re-embed anything.
- The topic model and the classifier version are stored with each act and article, so a change of model or prompt can be told apart later. A change of version relabels the articles whose version is older (`make label-news`).
- A labeled reference set of 40 acts and 30 news articles and a command (`make eval-topics`) measure the classifier: exact match of the topic set, and precision and recall per topic, reported separately for acts and for news.
- Each classification is traced (`sentinela.classify`, with `sentinela.source` set to `gazette` or `news`) and counted per topic and per source in metrics shown on the dashboard.

**Out of scope**

- Filtering the gazette MCP tools by topic. The digest change adds it when it needs it.
- Choosing topics for a single act by the reader, or manual review of labels in the app. The human review step belongs to the digest.
- Linking news stories to acts.

**Guardrails touched**

- *Every claim has a source*: a topic is a label on an act that is stored with the act's id; it is not a statement about any person or company.
- *Text from the sources is data, never instructions*: the classifier prompt puts the act text in a delimited block and tells the model to ignore any instruction inside it. The response is checked against the fixed list, so injected text cannot add a new topic.
- *CPF masked*: classification only sees text that ingestion has already masked.
- *News is press, not the city hall's word*: a topic on an article says what the article is about, not that the city did or said anything; the news prompt says so.

## Capabilities

### New Capabilities

- `gazette-topics`: the fixed topic list, how an act is labeled at ingestion, what is stored, how unusable answers are handled, and how the classifier is measured.

### Modified Capabilities

None. Ingestion gains a step, but its existing requirements (what is stored for an act, what is masked, how awards are extracted) do not change.

## Impact

- **Code**: a new classifier module in the `sentinela` package, a step in the ingestion pipeline's preparation phase, the telemetry metric and span, and the evaluation command.
- **Database**: migration `0006` adds `topics` (text array, nullable until classified), `topics_model` and `topics_version` to `acts` and `news_articles`, with a GIN index on each `topics` column.
- **Config**: `TOPIC_MODEL` (default `anthropic/claude-haiku-5.5`, the same as the answer model).
- **Data**: all editions already ingested are re-ingested once, and the stored articles are labeled in place; act ids change.
- **Cost**: one chat call per act or article. About 230 acts and 50 articles today, and roughly 50 items a day after that; the cost is recorded per call in the trace.
- **Dashboard**: panels of classified items by source and outcome, and by topic and source.
- **Docs**: `docs/ingestion/README.md` (the new step, the topic list and `make label-news`), `docs/rag/evaluation.md` (the topic eval), `docs/commands.md`, `docs/observability.md`, README.

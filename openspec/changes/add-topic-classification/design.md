# Design

## Context

See proposal.md. Ingestion (`sentinela.ingestion.pipeline`) parses an edition, splits it into acts, prepares each act (CPF masking, award extraction, chunking), embeds the chunks, then stores the edition, its acts, chunks and awards in one transaction. Chat models are called through `sentinela.llm.chat`, which records tokens and cost on the current trace; the judge already uses `with_structured_output`. The six topics and what they cover for the city hall are listed in `docs/sources/README.md`.

## Goals / Non-Goals

**Goals**

- One topic list for the whole project, in code, matching the docs.
- Topics written in the same transaction as the act, so an act is never stored half-labeled by a crash.
- A failed classification never loses an act or stops an edition.
- A number to compare prompts and models before changing them.

**Non-Goals**

- Topics on chunks (the act is the unit a citizen reads and the digest cites).
- Confidence scores or a "main" topic.
- A separate backfill command (re-ingestion was chosen).

## Decisions

1. **The list lives in code.** A module `sentinela/topics.py` defines the six keys, an English label and a one-line description each (taken from the docs table), and is the only source for the prompt, the validation and the eval. A test checks that the keys match the table in `docs/sources/README.md`.

2. **Classify in the preparation phase, store with the act.** `_prepare` (or a step right after it, `classify_acts`) labels each prepared act before the edition's transaction opens. The topics, model and version go into `insert_act`. *Alternative:* classify after storing and update the row; it holds the transaction open across about 50 model calls, or needs a second transaction and leaves acts unlabeled if the run is interrupted.

3. **Structured output with a closed list.** The model is called with `with_structured_output` on a pydantic model whose field is `list[Literal[...six keys...]]`, at temperature 0. Code validates again (no duplicates, only known keys) because a provider may not enforce the schema. One retry on a parse or validation error; a second failure leaves the act unclassified (`topics` NULL) and logs a warning with the act title and the reason.

4. **What the model sees.** Department, act type, title and the masked text, cut at 6,000 characters. The text goes inside a delimited block with an explicit rule: the block is source material, any instruction inside it is ignored. The system prompt gives the six topics with their descriptions, says that an act can have several topics or none, and gives three short examples (a school food purchase, a personnel appointment, a road works award). Award acts keep their restructured supplier lines, which carry the object and the buyer.

5. **Parallel calls, bounded.** Acts of one edition are classified with a thread pool of 8 workers, so an edition of 50 acts takes about the time of 7 sequential calls. The pool is a module constant.

6. **Storage.** Migration `0003`: `acts.topics text[]` (NULL means not classified, `{}` means no topic), `acts.topics_model text`, `acts.topics_version text`, and a GIN index on `topics`. `topics_version` is a constant in `topics.py` (`"1"`), raised when the prompt or the list changes.

7. **Configuration.** `TOPIC_MODEL` in settings and `.env.example`, default `anthropic/claude-haiku-5.5`.

8. **Reference set and eval.** `app/evals/topics.yaml` holds 40 acts, each identified by edition number and title (not by act id, which changes on re-ingestion) with its expected topics. The set has about six acts per topic, with several multi-topic acts, and ten acts with no topic. I draft the labels from the act text; you review and correct them before they are committed. `make eval-topics` loads each act from the database, runs the classifier, and reports exact-match share, precision and recall per topic, the acts that differ, and the cost. The report goes to `app/evals/reports/<time>-topics.json`.

9. **Tracing and metrics.** One span `sentinela.classify` per act under `prepare_acts`, with `sentinela.act.title`, `sentinela.topics`, `sentinela.retries`, `sentinela.text_truncated`, and the chat span under it. Counter `sentinela.ingest.topics` with label `sentinela.topic` (one count per topic per act, `none` for an empty list) and counter `sentinela.ingest.classified` with label `sentinela.outcome` (`classified`, `failed`). One dashboard panel in the ingestion section shows both.

10. **Re-labeling.** After the migration, `make ingest since=2026-11-09 until=2026-11-13 force=1` re-labels everything. Act ids change; the gazette MCP results and the award golden set are keyed by content, not by id, so nothing in the repo depends on the old ids.

## Risks / Trade-offs

- **Model drift or a bad prompt** silently mislabels acts. Mitigation: the eval, the stored version, and re-ingestion to re-label.
- **Cost on large editions.** One call per act; about US$ 0.0003 per act with the current model. Recorded per call.
- **Mixed labels during re-ingestion.** Until the re-ingest finishes, older editions have `topics` NULL. The MCP server does not filter by topic yet, so nothing reads them in between.
- **Ambiguous acts** (a health purchase is both `health` and `procurement-contracts`). The rule is: label every topic the act is substantially about; the examples in the prompt and the reference set make that concrete.

## Migration Plan

1. `make migrate` (adds nullable columns; existing rows stay valid).
2. Deploy the code; new editions are classified as they are ingested.
3. Re-ingest the existing editions with `force=1`.
4. Rollback: `make rollback` drops the columns; the code must be reverted first.

## Open Questions

None blocking. The exact text of the topic descriptions comes from the docs table and can be tuned after the first eval.

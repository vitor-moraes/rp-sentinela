## 1. Topic list and storage

- [x] 1.1 Create `app/src/sentinela/topics.py` with the six keys, labels, descriptions and `TOPICS_VERSION`, and a test that the keys match the table in `docs/sources/README.md`
- [x] 1.2 Write migration `0003` (`acts.topics text[]`, `topics_model`, `topics_version`, GIN index), apply it, roll it back and apply it again
- [x] 1.3 Add `TOPIC_MODEL` to settings and `.env.example`
- [x] 1.4 Extend `db.insert_act` to store topics, model and version, with a test

## 2. Classifier

- [x] 2.1 Create the classifier module: prompt with the topic descriptions and examples, delimited act text cut at 6,000 characters, structured output on a closed list, code-side validation, one retry
- [x] 2.2 Tests with a fake model: several topics, no topic, a value outside the list, invalid output twice (act left unclassified with a warning), text cut at the limit, an instruction inside the act text does not change the allowed values
- [x] 2.3 The `sentinela.classify` span (act title, topics, retries, text cut) and the counters `sentinela.ingest.topics` and `sentinela.ingest.classified`, with a telemetry test

## 3. Ingestion

- [x] 3.1 Classify the prepared acts of an edition with a pool of 8 workers before the store transaction, and pass the result to `insert_act`
- [ ] 3.2 Tests: an edition with one classification failure still stores every act; topics land on the right act
- [x] 3.3 Dashboard panel for classified acts by outcome and by topic

## 4. Reference set and eval

- [ ] 4.1 Draft `app/evals/topics.yaml` with 40 acts (about six per topic, several multi-topic, ten with no topic), identified by edition and title, and hand it over for review before committing; the 30 news drafts are in the same file and need the same review
- [x] 4.2 Add the topic eval (exact match, precision and recall per topic, differing acts, cost, JSON report) and `make eval-topics`, with a test of the metrics on a fixed example
- [x] 4.3 Docs: the topic step and list in `docs/ingestion/README.md`, the topic eval in `docs/rag/evaluation.md`, `docs/commands.md`, `docs/observability.md`, README

## 5. Re-label and verify

- [x] 5.1 Re-ingest 2026-11-09 to 2026-11-13 with `force=1`, without interrupting it, and check that every act has a topic list or is marked not classified, that awards and items are unchanged (41 and 266), and that the counters and the panel show data
- [ ] 5.2 Run `make eval-topics`, put the result in `docs/rag/evaluation.md`, and review the differing acts with you
- [x] 5.3 `make test` passes

## 6. News articles

- [x] 6.1 Classify news with a press prompt (`classify_article`), sharing the retry, validation and span logic with acts
- [x] 6.2 Classify new articles in `ingest_items` before each transaction and store the topics with `insert_news_article`; a classification failure stores the article with no topics
- [x] 6.3 `make label-news` labels stored articles with no topics or with an older classifier version, in place
- [x] 6.4 Count topics and outcomes by source (`sentinela.source`) and split the two dashboard panels by source
- [x] 6.5 Tests: the news prompt and delimiter, an unknown topic retried then left unlabeled, articles stored with topics, an article without label stored with none, empty articles not sent, in-place labeling updates only what it labels
- [x] 6.6 Draft 30 news reference labels in `app/evals/topics.yaml` and score acts and news separately in `make eval-topics`
- [x] 6.7 Bump `TOPICS_VERSION` to 2 after the news prompt rules for public procurement and education (acts were relabeled by re-ingestion, and the 50 articles by `make label-news`)
- [ ] 6.8 Review the 30 news draft labels with the user, as for the acts (the eval shows 0.8 exact match on news and 0.525 on acts against the drafts)

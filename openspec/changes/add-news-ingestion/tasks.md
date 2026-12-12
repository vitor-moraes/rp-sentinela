# Tasks

## 1. Storage

- [ ] 1.1 Migration `0004`: `news_articles` (guid unique, url, title, published_at, categories, body_text, ingested_at) and `news_chunks`; apply, roll back and apply again
- [ ] 1.2 Settings: `NEWS_FEED_URL` (default the ACidade ON feed) and `NEWS_TIMEOUT_SECONDS`, in `config.py` and `.env.example`

## 2. Reading the feed

- [ ] 2.1 Feed reader: fetch with timeout and one retry, parse items, return guid, title, url, published_at, categories, HTML body
- [ ] 2.2 HTML cleaner: drop scripts and styles, keep paragraph text; tests with a saved feed fixture and an article with script and links
- [ ] 2.3 CPF masking on article text with the gazette rule; test that a CPF is masked and a CNPJ is kept

## 3. Ingestion

- [ ] 3.1 Skip known guids before any model call; store each new article in its own transaction
- [ ] 3.2 Chunk and embed the article before its transaction
- [ ] 3.3 Per-article failure isolation: one bad item does not stop the run; the report names the guid and the reason
- [ ] 3.4 `make ingest-news` command and a run summary (stored, skipped, failed)

## 4. Observability

- [ ] 4.1 Root span `ingest.document` with `sentinela.source="news"`, a span per article with `news.guid`, and counters for stored, skipped and failed
- [ ] 4.2 Dashboard panel for news articles stored and failed per run

## 5. Verification

- [ ] 5.1 Run `make ingest-news` on the live feed; confirm the second run stores nothing
- [ ] 5.2 Check in the database: no HTML tags in `body_text`, no CPF digits in stored text, every article has a URL
- [ ] 5.3 Search one known story from the feed and confirm the result cites its URL
- [ ] 5.4 `make test` passes

## 6. Documentation

- [ ] 6.1 `docs/sources/acidade-on.md`: how the feed is read, what is stored, and the feed window
- [ ] 6.2 `docs/commands.md` and `docs/ingestion/README.md`: `make ingest-news`
- [ ] 6.3 README layout table and the observability doc (news source spans and panel)

# Proposal

## Why

The product shows the press view and the city-hall view side by side for each topic. Today only the Diário Oficial is ingested. The ACidade ON RSS feed (`https://www.acidadeon.com/ribeiraopreto/feed/`) publishes the full article text for about 50 recent stories, so the news base can start from it without scraping.

## What Changes

- A new ingestion source, `news`, reads the ACidade ON feed and stores each article once, keyed by its feed `guid`. Re-running the command only adds new articles.
- Each article is stored with its title, URL, publication time, categories, and cleaned body text (HTML removed).
- Article text is split into chunks, embedded through OpenRouter, and stored for search, reusing the existing `embed` and `store` steps.
- Articles are stored without topics in this version. Topic labels for news come in a later change, after `add-topic-classification` is merged; that change adds the topic columns and labels the stored articles.
- CPF numbers in article text are masked as `[CPF]`, the same rule as the gazette. CNPJs are kept.
- Telemetry follows the existing ingestion conventions: a `sentinela.source="news"` label, and an `ingest.document` root span per run with `news.guid` on each article.

Out of scope for this change:
- topic labels for articles (a later change, after `add-topic-classification` is merged);
- articles older than the feed window (the feed lists only the latest stories, about 50);
- the `news` MCP server (its own change, read-only);
- the daily digest and the cron that runs it;
- linking news stories to gazette acts;
- any use of news text for model training (never allowed; see the config rules).

## Impact

- New tables for articles and their chunks (migration `0004`).
- New settings for the feed URL and the request timeout.
- New command `make ingest-news`.
- Affected guardrails: news is used for search and citation only; answers will show short excerpts with a link.

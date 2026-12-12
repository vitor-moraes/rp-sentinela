# Design

## Context

See proposal.md. Acts and articles have different shapes: an act has an edition and a number; an article has a `guid`, a URL and a publication time. The existing `acts` table is tied to editions, so articles get their own tables rather than being forced into it.

## Decisions

- **Own tables:** `news_articles` (one row per `guid`, unique key) and `news_chunks` (text, embedding, and a full-text column), with the same embedding model and dimension as the gazette chunks, so one search query can read both.
- **Idempotent runs:** the run reads the feed, skips known `guid`s before any model call, and inserts each new article in its own transaction. Nothing is embedded for skipped articles, so re-running costs nothing.
- **Cleaning:** HTML is parsed with a standard parser; `<script>` and `<style>` content is dropped before text extraction. Links are kept as text only.
- **No topics yet:** articles are stored without topic columns. The later news-topics change adds `topics`, `topics_model` and `topics_version` to `news_articles` and labels the stored articles with the shared classifier, the same way acts are labeled.
- **Feed window accepted:** the feed lists only the latest stories (about 50). Stories older than that window are not ingested in this version; a later schedule keeps the base growing from the first run on.
- **Masking:** the same CPF rule as the gazette is applied to the cleaned text before chunking, so a masked number never reaches the chunks or the embeddings.
- **Feed cadence:** the command runs on demand (`make ingest-news`). A schedule is part of the daily-digest change, not this one.
- **Timeouts:** the feed request has a timeout and one retry. A feed that cannot be read fails the run with a clear error; it does not write anything.

## Open points

- Whether news topics should also be shown when the gazette has no act on the same topic. This only affects the view, and belongs to the news-topics change.

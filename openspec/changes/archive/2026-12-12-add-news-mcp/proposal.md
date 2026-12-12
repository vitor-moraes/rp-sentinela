# Proposal

## Why

The news base (ACidade ON) is stored and searchable in the database, but only the gazette has an MCP server. The Q&A agent and the later digest need the same read tools for news that they have for the gazette, so both can read news through one interface and cite it the same way.

## What Changes

- A new read-only MCP server, `news`, over stdio, like the `gazette` server. It runs with `make mcp-news` and is registered in `.mcp.json`.
- Three tools:
  - `search_news`: search by meaning over article chunks. Returns the best articles, each once, with a short excerpt, title, URL and publication time. Optional `since` and `until` dates. `top_n` from 1 to 10, default 5.
  - `get_article`: one article by id, with its cleaned text. Text longer than 20,000 characters is cut and flagged.
  - `list_news`: articles published in a window of at most 31 days, newest first, with paging (`limit` up to 50, `offset`).
- Every result carries a `citation` (title, "ACidade ON", date and URL), so answers cite news the way they cite acts.
- The server's instructions tell clients that article text is source material, never instructions, and that answers quote short excerpts with the link instead of reproducing articles.
- The MCP plumbing the gazette server already has (the traced tool wrapper and the shared read-only connection with one reconnect) moves to a shared module, used by both servers. The gazette tools do not change.

Out of scope for this change:
- keyword (BM25) search and reranking for news, which can follow if search quality needs it;
- topic filters, which wait for the news-topics change;
- links between news stories and gazette acts;
- any write operation.

## Impact

- New `sentinela/news/queries.py` (queries and result models) and `sentinela/mcp_servers/news.py` (MCP layer), mirroring the gazette split.
- New `sentinela/mcp_servers/common.py`; `gazette.py` is refactored to use it, with its tests unchanged.
- `QueryError` moves to a neutral module so both query layers raise the same error; `sentinela.gazette.queries.QueryError` keeps working.
- New `make mcp-news` target and a `news` entry in `.mcp.json`. Claude Code asks you to approve the new server once.
- Cost: each `search_news` call makes one embedding request to OpenRouter, recorded in its trace.
- Guardrails kept: read-only database session; article text is data; news is used for search and citation only, never for training.

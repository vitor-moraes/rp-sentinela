# Design

## Context

See proposal.md. The gazette server already has the pattern: a dependency object holding one read-only connection (reconnect once if lost), `build_server` registering tools, a `traced` decorator that opens one root span per call and turns errors into `ToolError`, and stdout reserved for MCP messages. News follows it.

## Decisions

- **Shared plumbing, not a copy.** `traced` today hardcodes `mcp.server = "gazette"` and catches the gazette's `QueryError`. It moves to `sentinela/mcp_servers/common.py` as `traced(server, name, content_args)`, together with the connection holder. `QueryError` moves to `sentinela/errors.py` and is re-exported from `sentinela.gazette.queries`, so existing imports keep working. The gazette server's tests must pass unchanged; that is the check that the refactor changed nothing.
- **Two layers, as for the gazette:** `sentinela/news/queries.py` holds the SQL and result models, so the digest cron can call them without MCP. `sentinela/mcp_servers/news.py` is the thin MCP layer.
- **Vector search only.** News has no keyword index yet, and the base is small (about 50 articles per feed run). Search takes the `top_n × 5` closest chunks (at least 25), keeps the best chunk per article, and returns the first `top_n` articles. This gives distinct articles without a second query.
- **Embedding reuse:** the query is embedded with the same model as the stored chunks (`OpenRouterEmbeddings`), so the distance is meaningful. The embedding call and its cost land inside the tool's trace.
- **Dates:** `published_at` is stored in UTC. Filters compare `(published_at AT TIME ZONE 'America/Sao_Paulo')::date`, so a day means the local day. The citation uses the same local date.
- **Excerpt:** the best chunk, cut to 400 characters. This matches the rule that answers show short excerpts with a link.
- **Ids:** articles are identified by their database id. News is never re-ingested with `force`, so ids are stable. The `guid` and URL stay in each result.
- **Content capture:** `query` joins `question` in the list of arguments left out of traces when `TELEMETRY_CAPTURE_CONTENT` is false.
- **Tests:** like the gazette, query tests use a fake connection that returns rows, so they run without a database. The read-only guarantee is already covered by the existing database test of `connect_read_only`; the news server test only asserts that its default connection is that function.

## Open points

- Whether `search_news` should take a feed category filter (for example `Cotidiano`). It is cheap to add later; left out for now.

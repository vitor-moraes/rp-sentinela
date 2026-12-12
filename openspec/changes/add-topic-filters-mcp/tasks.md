## 1. Shared filter and retrieval

- [x] 1.1 Add `check_topic` to `sentinela/topics.py` (key or `QueryError` listing the six keys), with tests
- [x] 1.2 Add the topic filter to `_VECTOR_SQL` (`topics @> ARRAY[...]`), store act topics in the keyword index and filter in `KeywordIndex.search`, and pass `topic` through `retrieve`; tests that a filtered retrieval returns only labeled acts and that no topic gives the same results as before
- [x] 1.3 Record `sentinela.filter.topic` on the `sentinela.retrieve` span

## 2. Gazette and news servers

- [x] 2.1 `ActRef.topics` from `_REF_COLUMNS`; `topic` filter in `list_acts` (count and page); topics for `search_acts` results read in one query by act id
- [x] 2.2 `topic` on the `search_acts` and `list_acts` tools, with the label caveat in their descriptions; tests with the fake connection (filter passed, unknown key is a tool error, topics on references, null when unclassified)
- [x] 2.3 `NewsRef.topics`; `topic` filter in `search_news` and `list_news`; the tools and their descriptions; tests as in 2.2

## 3. Topics server

- [x] 3.1 `sentinela/topics_queries.py`: `list_topics(conn, since=None, until=None)` with per-source counts and unclassified counts, and `topic_items(conn, topic, since, until, limit, offset)` with two paginated lists built from `ActRef` and `NewsRef`; 31-day window, limit 1 to 50, local day for articles
- [x] 3.2 `mcp_servers/topics.py` with the two tools, instructions on labels and source kinds, read-only connection, `make_traced("topics", ...)`; `make mcp-topics` and a `topics` entry in `.mcp.json`
- [x] 3.3 Tests: in-memory client lists both tools; bad topic, bad date, long window and bad limit are tool errors; result counts; stdio test that the server answers `tools/list` and writes only protocol messages to stdout

## 4. Docs

- [x] 4.1 `docs/mcp/topics.md`; the `topic` filter and the label caveat in `docs/mcp/gazette.md` and `docs/mcp/news.md`; README server table; `docs/commands.md`; `docs/observability.md` (`mcp.server=topics`, `sentinela.filter.topic`)

## 5. Verify on real data

- [x] 5.1 `make test` passes
- [x] 5.2 Through the `.mcp.json` command: `list_topics` for 2026-11-09 to 2026-11-13 matches a direct SQL count; `topic_items` for `water-sanitation` on that window returns only labeled acts and articles with citations; `search_acts` with topic `health` returns only health acts; the traces `mcp.tool <name>` appear in Tempo
- [x] 5.3 You: approve the `topics` server in Claude Code and call a tool

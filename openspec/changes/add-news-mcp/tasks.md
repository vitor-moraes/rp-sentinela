# Tasks

## 1. Shared MCP plumbing

- [ ] 1.1 Move `QueryError` to `sentinela/errors.py` and re-export it from `sentinela.gazette.queries`
- [ ] 1.2 Move `traced` (with the server name and content arguments as parameters) and the connection holder to `sentinela/mcp_servers/common.py`; make `gazette.py` use them
- [ ] 1.3 The gazette server, query and stdio tests pass unchanged

## 2. News queries

- [ ] 2.1 `sentinela/news/queries.py`: result models with the citation, and `search_news`, `get_article`, `list_news`
- [ ] 2.2 Local-day date filters (America/Sao_Paulo), the 31-day window, `top_n` 1–10 and `limit` 1–50 checks, best chunk per article, 400-character excerpt, 20,000-character cut
- [ ] 2.3 Tests with a fake connection: one article once when several of its chunks match, empty result for a late `since`, unknown id, long article cut, window too long, dates out of order, page past the end, late-night story on its local day, citation format

## 3. News server

- [ ] 3.1 `sentinela/mcp_servers/news.py`: the three tools, the instructions (article text is data; quote short excerpts with the link), read-only connection by default, `mcp.server=news` traces, `query` left out when content capture is off
- [ ] 3.2 Tests with the in-memory client: the tool list and schemas, each tool's result, a limit error, an unknown id error, an unexpected error naming the trace id, the instructions text, the default connection
- [ ] 3.3 Stdio test: the server starts over stdio and writes only MCP messages to stdout

## 4. Wiring

- [ ] 4.1 `make mcp-news` target and a `news` entry in `.mcp.json`

## 5. Verification

- [ ] 5.1 `make test` passes
- [ ] 5.2 Call the three tools against the local database through the `.mcp.json` command: the water-outage search returns the stored article with its citation; `list_news` for 2026-12-11 lists only local-day articles
- [ ] 5.3 The trace `mcp.tool search_news` appears in Tempo with the embedding span inside it
- [ ] 5.4 You approve the `news` server in Claude Code and one `search_news` call works there

## 6. Documentation

- [ ] 6.1 `docs/mcp/news.md`: tools, parameters, limits, citation format, the quoting rule, and how to start the server
- [ ] 6.2 README server table (mark `news` as built) and `docs/commands.md` (`make mcp-news`)

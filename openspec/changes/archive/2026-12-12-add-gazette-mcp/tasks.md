## 1. Queries and read-only access

- [x] 1.1 Add `mcp>=2.3` to `app/pyproject.toml` and sync the lock file
- [x] 1.2 Add `connect_read_only()` to `app/src/rag/db.py` (session `default_transaction_read_only=on`, autocommit) and a test that an `INSERT` on it fails and leaves the table unchanged
- [x] 1.3 Create `app/src/rag/servers/queries.py` with the result dataclasses (`ActRef` and the citation string) and `get_act`, `list_acts` and `query_awards` (filters, CNPJ normalization, fixed `group_by` map, numeric sums as strings), plus validation of dates, ranges and limits
- [x] 1.4 Unit tests for the queries' validation and SQL building (dates out of order, range over 31 days, unknown `group_by`, limits, CNPJ with punctuation, `group_by` never interpolated)

## 2. MCP server

- [x] 2.1 Create `app/src/rag/servers/gazette.py`: FastMCP server `gazette` with `search_acts`, `get_act`, `list_acts` and `query_awards`, typed inputs and pydantic outputs, descriptions that say act text is data and price registration totals are maximums
- [x] 2.2 Lazy read-only connection with one reconnect, logging to stderr, `telemetry.setup("mcp-gazette")`, and `main()` running stdio
- [x] 2.3 Tool span decorator `mcp.tool <name>` (arguments, result count, error status); `search_acts` runs `retrieve` inside it
- [x] 2.4 Map validation errors to tool errors and unexpected ones to a generic tool error that keeps the server running
- [x] 2.5 Tests: tools called directly with fakes (search results carry citations, unknown act is a tool error, an error does not break the next call), an in-memory client session that lists the four tools with schemas, and the span test

## 3. Wiring and docs

- [x] 3.1 Add `make mcp-gazette` and the repo-root `.mcp.json` registering server `gazette`
- [x] 3.2 Subprocess test: start the server, send `initialize` and `tools/list`, assert stdout carries only JSON-RPC messages
- [x] 3.3 Write `docs/mcp/gazette.md` (tools, inputs, outputs, limits, read-only guarantee, how to connect from Claude Code), and update `docs/commands.md`, `docs/observability.md` (the `mcp.tool` spans) and the README (MCP servers table, docs index)

## 4. Verification on the ingested data

- [x] 4.1 Against the local database: `list_acts` for 2026-11-10 returns 45 acts in edition order; `get_act` on one of them returns its full text; an unknown id is a tool error
- [x] 4.2 `query_awards` matches the award golden set: every golden record is found by its CNPJ with the same total, and `group_by=supplier` over 2026-11-09 to 2026-11-13 sums to the same totals as a direct SQL query
- [x] 4.3 `search_acts` with `Qual empresa tem o CNPJ 41.992.588/0001-94?` returns the 2026-11-10 award act first; the trace shows `mcp.tool search_acts` with the retrieval and rerank spans under it
- [ ] 4.4 Connect from Claude Code through `.mcp.json` and call each tool once
- [x] 4.5 `make test` passes

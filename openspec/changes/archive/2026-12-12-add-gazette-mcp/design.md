# Design

## Context

See proposal.md. The retrieval (`rag.retrieval.retrieve`, hybrid search with Cohere reranking, filters by act type and date) and the award tables (`awards`, `award_items`) already exist. The server adds no new data; it exposes what is there, read-only, to MCP clients over stdio. The first clients are Claude Code (through `.mcp.json`) and, later, the Q&A agent and the daily digest.

## Goals / Non-Goals

**Goals**

- One process per client, started on demand, with four typed tools.
- Every result citable, including sums.
- The server cannot write, by construction and not only by convention.
- Tool calls visible in Grafana like the other entrypoints.

**Non-Goals**

- HTTP transport, authentication, multi-user use.
- Free-form SQL, write tools, prompts or resources (tools only for now).
- Caching across processes; the BM25 index is built once per server process.

## Decisions

1. **Official MCP Python SDK, `MCPServer`, stdio.** `mcp>=2.3` (`mcp.server.mcpserver.MCPServer`, the 2.x name of FastMCP), `server.run("stdio")`. Tools are plain typed functions; the SDK builds the input schemas from the type hints and docstrings, and pydantic models give structured output. *Alternative:* the lower-level `Server` API; more code for no gain with four tools.

2. **Module layout: `rag/servers/gazette.py` and `rag/servers/queries.py`.** `queries.py` holds plain functions that take a connection and return pydantic models (the same models the tools return) (`list_acts`, `get_act`, `query_awards`); `gazette.py` only adapts them (and `retrieve`) to MCP tools. The same functions will be called directly by the digest cron and in tests, which keeps the MCP layer thin. The package is `servers`, not `mcp`, to avoid shadowing the SDK's `mcp` package.

3. **Read-only by the database, not just the code.** The server connects with `options="-c default_transaction_read_only=on"`, so any `INSERT`/`UPDATE`/`DELETE`/DDL fails with `cannot execute ... in a read-only transaction`. A test asserts this. *Alternative:* a separate Postgres role with only `SELECT`; stronger but needs a migration and role management in compose. Worth it when the server is exposed over HTTP; noted as a later step.

4. **One long-lived connection per server process.** Opened lazily on the first call, in autocommit mode so each call sees fresh data and an error in one call does not poison the next. If the connection is lost, the next call reconnects once. The BM25 index (built in about 0.7 s) is reused across calls in the same process.

5. **Stdout stays clean.** Logging is configured to stderr before anything else runs, and `telemetry.setup("mcp-gazette")` is called with its console output off. A test runs the server as a subprocess, sends `initialize` and `tools/list`, and checks that every line on stdout is a JSON-RPC message.

6. **Shared citation shape.** A pydantic `ActRef` (act_id, title, act_type, department, edition, published_on, page, citation) is embedded in every result: `SearchHit` (ActRef + text + whole_act + rank), `Act` (ActRef + content + truncated), `ActList` (items + total + limit + offset), `AwardRow` (ActRef + award fields + items), `AwardGroup` (key, cnpj when grouping by supplier, total, count, price_registration_count, act_ids). The citation string is built the same way as `Source.citation`.

7. **Act types.** `act_type` filters are checked against the classifier's fixed list (`ACT_KEYWORDS` in lower case, plus `other`), since stored types are lower-case first words of the title (`edital`, not `EDITAL DE ADJUDICAÇÃO`). An unknown value is a tool error listing the valid ones.

8. **Limits.** `search_acts`: `top_n` default from settings (3), at most 10. `get_act`: content capped at 20 000 characters (`truncated=true` beyond; the largest act today is under that). `list_acts`: `limit` 1 to 200 (default 50), range at most 31 days. `query_awards`: `limit` 1 to 200 (default 50) for records; groups are not paginated but capped at 200 rows, sorted by total descending. Limits are module constants, not settings, until a client needs them changed.

9. **Award filters and sums in SQL.** `query_awards` builds one parameterized query: CNPJ normalized to 14 digits before comparing; supplier and buyer with `ILIKE '%' || %s || '%'`; tender number exact; dates on `editions.published_on`. `group_by` maps to a fixed set of `GROUP BY` expressions (`supplier_name, cnpj` / `buyer` / `modality, tender_number`) chosen from a dict, never interpolated from input. Sums use `numeric` and are returned as strings with two decimals so no float rounding reaches the client.

10. **Errors.** Validation errors (dates out of order, range too wide, unknown `group_by`, limits out of range, act not found) raise `ToolError` with a plain message; FastMCP returns them as `isError` results and the server keeps running. Unexpected exceptions are logged with the trace id and returned as a generic tool error.

11. **Tracing.** A decorator wraps each tool in a root span `mcp.tool <name>` with `mcp.tool.name`, the arguments as `mcp.arg.*` (question text included, as in `rag.ask`), `mcp.results` and error status. `search_acts` runs `retrieve` inside it, so the existing `rag.retrieve`, search and rerank spans become its children and rerank cost lands on the trace.

12. **How clients start it.** `make mcp-gazette` runs `uv --directory app run python -m rag.servers.gazette`. The repo-root `.mcp.json` registers the same command as server `gazette`, so Claude Code offers it in this project. The command reads `.env` through the existing settings.

## Risks / Trade-offs

- **Act text is untrusted.** A client model reads act text that could contain instructions. Mitigation: text is returned in data fields, and tool descriptions say act content is source material, not instructions. The agents (later changes) add their own guard.
- **Reranking costs money per search.** Each `search_acts` call makes one rerank call (about US$ 0.0002). Accepted; the cost is on the trace.
- **Award sums can mislead.** Price registration totals are ceilings. Mitigation: `price_registration` on every row, a count per group, and the tool description says so.
- **Read-only via session setting.** A client cannot change it, but code in the server could `SET` it off. Mitigation: no tool runs arbitrary SQL; a separate read-only role comes with the HTTP transport.

## Migration Plan

No migration. New dependency `mcp`, new files, new make target and `.mcp.json`. Rollback is removing them.

## Open Questions

None blocking. The read-only Postgres role and HTTP transport are deferred until a remote client exists.

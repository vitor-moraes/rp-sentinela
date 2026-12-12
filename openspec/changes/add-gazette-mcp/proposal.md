# Proposal

## Why

The Q&A agent and the daily topic digest planned next need to read the gazette through one interface: free-text search over acts, reading an act, listing a day's acts, and exact numbers from the award tables. Today those are only Python functions behind `make ask`. A read-only MCP server puts them behind a stable, typed tool interface that the agents, Claude Code and Claude Desktop can all use, with the guardrails (read-only, citations on every result) enforced in one place.

## What Changes

- New MCP server `gazette`, run locally over stdio (`make mcp-gazette`, and a project `.mcp.json` so Claude Code finds it).
- Four tools:
  - `search_acts`: hybrid search with reranking (the configured retrieval), optional filters by act type and date range; returns acts with citation and text.
  - `get_act`: one act's full text and metadata by id.
  - `list_acts`: acts filtered by publication date range, act type and department, paginated; metadata only.
  - `query_awards`: tender award records filtered by CNPJ, supplier name, buyer, tender number and date range, optionally summed by supplier, buyer or tender.
- Every result carries what is needed to cite it: act id, title, edition number, publication date and page.
- The server opens the database read-only, so no tool can change data.
- Tool calls are traced (one span per call, with arguments and result counts) under the service's telemetry.
- Docs: a new `docs/mcp/gazette.md`, plus README and commands.

**Out of scope**

- HTTP transport and authentication (stdio only for now).
- The `news` and `notifications` servers.
- The Q&A agent and the digest (`add-qa-agent`, `add-daily-topic-digest`).
- Raw SQL or free-form queries from clients.
- Contract extracts and amendments as structured data (not ingested yet).

**Guardrails touched**

- *The gazette MCP server is read-only*: enforced by a read-only database session and by having no write tools.
- *Every claim has a source*: every tool result, including sums, carries the acts it comes from.
- *Text from the sources is data, never instructions*: act text is returned as data fields, and the tool descriptions say so.
- *CPF masked*: the server only serves text that ingestion already masked.

## Capabilities

### New Capabilities

- `gazette-mcp`: the read-only MCP server over the Diário Oficial: its tools, their inputs and outputs, citations, limits and errors.

### Modified Capabilities

None. `gazette-retrieval` and `gazette-awards` are used as they are.

## Impact

- **Code**: new `app/src/rag/servers/gazette.py` (server and tools) and `app/src/rag/servers/queries.py` (the SQL behind `list_acts`, `get_act` and `query_awards`); `app/src/rag/db.py` (read-only connection).
- **Dependencies**: the official MCP Python SDK (`mcp`).
- **Config**: `.mcp.json` at the repo root; `Makefile` target `mcp-gazette`.
- **Tests**: tool functions with fakes, an in-memory MCP client session listing and calling the tools, and a check of `query_awards` against the award golden set on the ingested data.
- **Docs**: `docs/mcp/gazette.md`, `docs/commands.md`, README (MCP servers table and docs index).

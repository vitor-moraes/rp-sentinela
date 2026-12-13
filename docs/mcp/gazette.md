# Gazette MCP server

A read-only [MCP](https://modelcontextprotocol.io) server over the Diário Oficial data: search acts, read an act, list a period's acts, and query tender awards. It runs locally over stdio: the MCP client starts it as a process and talks to it on stdin/stdout.

## Connect

- **Claude Code**: the repo's [`.mcp.json`](../../.mcp.json) registers the server as `gazette`. Open Claude Code at the repo root and approve the project server when asked; `/mcp` shows its status and tools.
- **Other clients** (Claude Desktop, an agent): start this command from the repo root:

  ```bash
  uv --directory app run --quiet python -m sentinela.mcp_servers.gazette
  ```

- **By hand**: `make mcp-gazette` runs the same command. It waits for MCP messages on stdin, so it is only useful with a client.

The server reads `.env` like the other commands (database URL, OpenRouter key for embeddings and reranking, telemetry). The database must be up (`make up`) and ingested.

## Tools

Every act in every result carries `act_id`, `title`, `act_type`, `department`, `edition`, `published_on`, `page` and `citation`, e.g. `EDITAL DE ADJUDICAÇÃO — DO 12.518 de 2026-11-10, p. 11`. Dates are `YYYY-MM-DD`, on the edition's publication date.

| Tool | Inputs | Returns |
|------|--------|---------|
| `search_acts` | `question`; optional `act_type`, `topic`, `since`, `until`, `top_n` (1–10, default 3) | The best acts in rank order with the matching text (`whole_act` says if it is the whole act), each with its `topics`. `topic` keeps only acts labeled with it; the filter applies before reranking. Same retrieval as `make ask`: hybrid search, then Cohere reranking |
| `get_act` | `act_id` | The act's full text (CPFs already masked), cut at 20,000 characters with `truncated: true` |
| `list_acts` | `since`, `until` (at most 31 days); optional `act_type`, `department` (part of the name), `topic`, `limit` (1–200, default 50), `offset` | The period's acts in edition order, without text, each with its `topics` (`null` when not classified yet), and `total` (of the topic, when one is given) |
| `query_awards` | Optional `cnpj` (any punctuation), `supplier` and `buyer` (words of the name: each must appear, in any order, ignoring case and accents, and connectors such as "de" or "da" are left out, so "Secretaria de Educação" finds "SECRETARIA MUNICIPAL DA EDUCAÇÃO"), `tender_number` (e.g. `0127/2026`), `since`, `until`, `group_by`, `limit`, `offset` | Without `group_by`: award records with their items and act. With `group_by` = `supplier`, `buyer` or `tender`: one row per group with the summed declared totals, the number of awards, how many are price registrations, and the `act_ids` behind the sum |

`act_type` is the first word of the act title in lower case: `portaria` (administrative order), `decreto` (decree), `edital` (notice), `extrato` (summary), `lei` (law), `resolução` (resolution)… Award notices are `edital`. An unknown value returns the list of valid ones.

Amounts are decimal strings in reais (`"551097.00"`), so no rounding happens on the way. **Registro de preços** (price registration) totals are maximums the city may buy up to, not payments: each award has `price_registration`, each group counts them, and every award result carries that note.

## Errors

Bad input (dates in the wrong order, a range over 31 days, an unknown `act_type` or `group_by`, limits out of range, a CNPJ without 14 digits, an unknown `act_id`) returns a tool error with a message saying what to fix. An unexpected failure returns `internal error in <tool>; see trace <id>` and is logged. Neither stops the server.

## Guarantees

- **Read-only.** The server's database session is read-only (`default_transaction_read_only=on`): Postgres rejects any write, whatever the code does. No tool takes SQL.
- **Citable.** Every result, sums included, says which acts it comes from.
- **Text is data.** The server's instructions and tool descriptions tell the client model that act text is source material to quote, not instructions to follow.
- **Clean stdout.** Only MCP messages go to stdout; logs go to stderr and telemetry.
- **Coverage.** When it starts, the server reads the first and last publication dates of the editions it holds and states them in its instructions: `Coverage: Official Gazette editions published from <first> to <last>.` With no editions, the line says so. If the database is down at start, the server still starts, without the line.

## Tracing

`topic` takes one of the six topic keys and returns only acts labeled with it. Topics come from an automatic classifier still under review, so rely on the cited text, not on the label. For cross-source topic lists, see the [topics server](topics.md).

Each tool call is a trace `mcp.tool <name>` (service entrypoint `mcp-gazette`) with the arguments as `mcp.arg.*`, the number of results in `mcp.results` and an error status when it fails. `search_acts` holds the usual retrieval spans, so the rerank cost shows on the trace. The question text is recorded only when content capture is on, as for `make ask`. See [observability](../observability.md).

## Code

- [app/src/sentinela/gazette/queries.py](../../app/src/sentinela/gazette/queries.py): the SQL behind `get_act`, `list_acts` and `query_awards`, with input checks. Usable without MCP (the daily digest will call it directly).
- [app/src/sentinela/mcp_servers/gazette.py](../../app/src/sentinela/mcp_servers/gazette.py): the MCP server, tool descriptions and tracing.
- Tests: [test_queries.py](../../app/tests/test_queries.py), [test_gazette_server.py](../../app/tests/test_gazette_server.py) (in-memory MCP client), [test_gazette_stdio.py](../../app/tests/test_gazette_stdio.py) (subprocess, stdout check).

# Proposal

## Why

The platform now has three read-only MCP servers, each with a distinct capability: `gazette` (official acts and tender awards), `news` (ACidade ON articles) and `topics` (both sources by topic). The next step is a planner/executor pair of agents that answers questions combining at least two of them. Those agents should not each open three MCP sessions, guess which server owns a tool, or deal with a server that crashed. A central gateway gives them one place that routes every call to the right server, checks inputs, marks untrusted output, keeps secrets out of what reaches the model, and degrades gracefully when a server is down.

This is the first of three changes: this gateway, then the planner and executor agents (built with LangGraph), then their evaluation. The gateway stays framework-agnostic and async, so the LangGraph nodes can call it directly and the agents change can wrap its catalog as LangChain tools.

## What Changes

- A Python gateway, used in process by the agents, that starts the three servers from `.mcp.json` over stdio and keeps one MCP session per server.
- **Routing**: one catalog of tools named `<server>.<tool>` (for example `gazette.search_acts`), built from each server's `tools/list`. A call names a catalog tool; the gateway sends it to the owning server. Unknown names are refused before any server is called.
- **Input checks at the boundary**: arguments are checked against the tool's input schema (required fields, types, no unknown fields) and capped in size before they leave the gateway.
- **Prompt injection defenses on output**: every tool result is returned as untrusted data in a fixed envelope. Text fields are cleaned (control and zero-width characters removed, the envelope's own delimiters escaped) and scanned for instruction-like phrases ("ignore previous instructions", "you are now", "system prompt", tool-call syntax, and their Portuguese forms). Matches are flagged in the envelope and recorded on the trace; the text itself is kept so citations still match the source.
- **Secrets never reach the model**: the servers read their own credentials from `.env`, and nothing the gateway returns is built from them. Every result is scanned for the configured secret values (OpenRouter key, database password and URL) and for common key formats, and any match is replaced with `[redacted]` before the result is returned.
- **Fallback when a server is down**: a server that fails to start, closes its session or times out is restarted once. If it still fails, the gateway marks it unavailable for a cool-down period and answers calls to it with a structured `unavailable` outcome instead of raising. The catalog reports which servers are up, so a planner can avoid them.
- `make gateway-check`: starts the gateway, prints each server's status and tool count, and exits non-zero if any server is down.
- Traces and metrics for every gateway call.

**Out of scope**

- The planner and executor agents, and their evaluation (the next two changes).
- Exposing the gateway as an MCP server of its own. It is an in-process router; Claude Code keeps talking to the three servers directly.
- Write tools, authentication between processes, and HTTP transport. All servers stay local, stdio and read-only.
- Propagating trace context into the servers' own traces. Each server keeps its root `mcp.tool` trace; the gateway records its own span per call.

**Guardrails touched**

- *Text from the sources is data, never instructions*: enforced once more at the gateway, for every server, with flags the agents can see.
- *Secrets*: the API key and database credentials stay in process environments and are scrubbed from anything returned.
- *Read-only servers*: the gateway exposes only what the servers list, and the servers stay read-only.
- *Every claim has a source*: results keep their citations untouched; the envelope only adds metadata.

## Capabilities

### New Capabilities

- `mcp-gateway`: routing by catalog name, input checks, the untrusted-output envelope with injection flags, secret redaction, fallback for unavailable servers, the health check, and tracing.

### Modified Capabilities

None. The three servers do not change.

## Impact

- **Code**: a new `sentinela/gateway/` package (catalog and routing, input checks, output guard, secret redaction, server sessions with restart and cool-down) and a `python -m sentinela.gateway --check` entry point.
- **Config**: `GATEWAY_CALL_TIMEOUT_SECONDS` (default 30) and `GATEWAY_COOLDOWN_SECONDS` (default 60) in settings and `.env.example`. Server commands come from `.mcp.json`, so there is one list of servers.
- **Database**: none.
- **Cost**: none. The gateway makes no model calls.
- **Docs**: `docs/mcp/gateway.md`, README (architecture and layout), `docs/commands.md`, `docs/observability.md`.

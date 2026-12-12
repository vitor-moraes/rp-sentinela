# Design

## Context

See proposal.md. The three servers (`gazette`, `news`, `topics`) run over stdio from the commands in `.mcp.json`, are read-only, and turn bad input into MCP tool errors (`is_error` results). The MCP Python SDK v2 client (`mcp.Client`) accepts either `StdioServerParameters` or an in-process `MCPServer`, which the server tests already use. Settings hold `openrouter_api_key` (a `SecretStr`) and `database_url`. Telemetry helpers (`telemetry.span`, `telemetry.capture_content`, counters on `telemetry.meter`) are shared by the whole package.

The next change builds the planner and executor with LangGraph. LangGraph nodes can be async, so the gateway is async and has no dependency on LangGraph or LangChain.

## Goals / Non-Goals

**Goals:** one async object the agents use for every MCP call; routing by catalog name; input checks; untrusted-output envelope with injection flags; secret redaction; restart, retry and cool-down per server; a health check; tracing.

**Non-Goals:** an MCP-facing gateway, HTTP, authentication, write tools, the agents themselves, cross-process trace propagation.

## Decisions

1. **Package layout.** `sentinela/gateway/` with `config.py` (servers from `.mcp.json`), `sessions.py` (one `ServerSession` per server: start, call, restart, cool-down), `checks.py` (argument validation), `guard.py` (cleaning, injection flags, redaction), `gateway.py` (catalog, routing, outcomes, tracing) and `__main__.py` (`--check`). Each part is testable alone.

2. **Async API, used as a context manager.**
   ```python
   async with Gateway.from_project() as gw:
       catalog = gw.catalog()            # tools by "<server>.<tool>", plus unavailable servers
       outcome = await gw.call("news.search_news", {"query": "falta de água"})
   ```
   `Outcome` is a Pydantic model: `status` (`ok`, `error`, `invalid`, `unavailable`), `tool`, `server`, `result` (the structured content, or None), `message`, `flags`, `redactions`, `retried`, `untrusted` (always true for `ok`). A caller never needs try/except for an MCP problem. Programming errors (calling before opening) still raise.

3. **Targets are injectable.** `Gateway(targets: dict[str, StdioServerParameters | MCPServer | Callable[[], ...]])`. `from_project()` reads `.mcp.json` and resolves `uv --directory app ...` relative to the repo root. Tests pass in-process `MCPServer` objects (a tiny fake server per scenario: one that echoes, one that injects, one that leaks a fake secret, one that dies), so the routing, guard and fallback are tested without the database or subprocesses. One integration test opens the real project servers and skips when the database is down, as the query tests do.

4. **Argument checks are a small hand-written validator, not a JSON Schema library.** The three servers' schemas only use objects, strings, integers, nulls and `anyOf` for optional values. The validator checks required keys, unknown keys, those types and a 2,000-character string cap. A library would accept more of JSON Schema than we use and add a dependency; if a server adds a richer schema, the validator refuses unknown constructs loudly (an `invalid` outcome saying the schema is unsupported), so it cannot silently pass bad input.

5. **Injection defense: flag and clean, do not rewrite.** Rewriting or deleting suspicious sentences would break citations and could be abused to hide real content. The guard walks the structured result, and for every string:
   - removes control characters (except newline and tab) and zero-width characters (U+200B–U+200D, U+2060, U+FEFF);
   - escapes the envelope delimiters `<untrusted>` and `</untrusted>` so text cannot close the block the agent prompt will put it in;
   - matches a short list of patterns, case- and accent-insensitive, in English and Portuguese: ignore/disregard previous instructions, "you are now", "system prompt", "new instructions", "act as", role markers such as `assistant:` at a line start, and tool-call syntax (`<tool_call>`, `{"tool":`, `function_call`). Each match becomes a flag `{path, pattern, excerpt}` with an excerpt of at most 80 characters.
   The agents change will put envelope content inside `<untrusted>` blocks and tell the model to treat flagged text as data. Flags are a signal, not a filter.

6. **Secret redaction uses known values first, then shapes.** At start the gateway collects the secret values from settings: the OpenRouter key, the full database URL and its password (parsed from the URL). Every string in a result or message is searched for those literal values, then for shapes: `sk-or-` and `sk-` style keys of 20 or more characters, `Bearer <token>`, and `postgres(ql)://user:password@` with a non-empty password. Matches become `[redacted]` and are counted. Known values matter most: a shape list alone would miss a key in an unusual format.

7. **Secrets stay where they are read.** Each server reads its own settings from `.env` (the database URL and, for `gazette` and `news`, the OpenRouter key used to embed search queries). The gateway does not read secrets to pass them anywhere: it starts the servers with the command from `.mcp.json`, loads the secret values only to search for them in outputs, and never puts environment values in the catalog, an outcome, a log line or a span. The model that will plan and execute sees only catalog entries and outcomes.

8. **Fallback: restart once, then cool down.** `ServerSession.call` wraps the MCP call in `anyio.fail_after(timeout)`. On a closed session, a failed start or a timeout, it closes the session, starts it again and retries the call once. If the retry fails, the session records `down_until = now + cooldown` and the last error (redacted). While down, calls return `unavailable` immediately, without trying to start the server. The first call after the cool-down tries to start it again. A tool error from a healthy server (`is_error`) is an `error` outcome, never a reason to restart.

9. **Catalog refresh.** The catalog is built at open from `tools/list` of every server that starts. A server that comes back after a cool-down refreshes its part of the catalog. A server down at open is listed under `unavailable` with its reason, so the planner can plan around it.

10. **What is traced.** A span `gateway.call` per call, with `gateway.tool`, `gateway.server`, `gateway.outcome`, `gateway.retried`, `gateway.flags`, `gateway.redactions`, and `gateway.arg.*` only when content capture is on. A span `gateway.start` per server start, with the server and the result. Counters: `sentinela.gateway.calls` (by `gateway.server`, `gateway.outcome`) and `sentinela.gateway.flags` (by `gateway.server`). The servers' own `mcp.tool` traces are separate traces (stdio does not carry the context); both carry the tool name and time, which is enough to match them by hand.

11. **No migration.** Nothing is stored.

## Risks / Trade-offs

- **Pattern lists miss new phrasings.** Flags are a basic defense, as the brief asks. The real protection is structural: tool output is always data in an untrusted block, and the executor can only call tools the plan allowed (next change).
- **Redaction false positives.** A long random token in an article could be redacted. It is rare in gazette and news text and is counted on the trace, so it can be seen.
- **Process start cost.** Opening the gateway starts three `uv run` processes, a few seconds in total. The agents open it once per run, not per call.
- **Stdio servers share the machine.** A server that hangs is killed on restart; the timeout bounds the wait.

## Migration Plan

None. `make gateway-check` is the first command to run after merging, with the database up.

## Open Questions

None.

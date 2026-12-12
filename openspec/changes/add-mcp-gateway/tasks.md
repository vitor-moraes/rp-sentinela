## 1. Configuration and sessions

- [x] 1.1 Read server commands from `.mcp.json` (`gateway/config.py`), resolving the working directory to the repo root; add `GATEWAY_CALL_TIMEOUT_SECONDS` and `GATEWAY_COOLDOWN_SECONDS` to settings and `.env.example`
- [x] 1.2 `ServerSession`: start a stdio or in-process server, list tools, call with a timeout, restart and retry once, cool-down while down; tests with fake in-process servers (normal, slow, dying, coming back after the cool-down)

## 2. Boundary checks

- [x] 2.1 Argument validator for the schema constructs the servers use (required, unknown fields, string, integer, null, anyOf, 2,000-character cap, unsupported constructs refused); tests on the real tool schemas of the three servers
- [x] 2.2 Output guard: remove control and zero-width characters, escape `<untrusted>` delimiters, flag instruction-like phrases in English and Portuguese with path and excerpt; tests with injected act and article text
- [x] 2.3 Secret redaction: known values from settings (OpenRouter key, database URL and password) and key and connection-string shapes, in results and in error messages; tests with a fake server that leaks a fake key and a fake URL

## 3. Gateway

- [x] 3.1 `Gateway`: catalog of `<server>.<tool>` with descriptions and schemas, unavailable servers listed with a reason, routing, the `Outcome` model (`ok`, `error`, `invalid`, `unavailable`), close all sessions on exit
- [x] 3.2 Tracing: `gateway.call` and `gateway.start` spans, counters `sentinela.gateway.calls` and `sentinela.gateway.flags`, arguments only with content capture; a telemetry test
- [x] 3.3 Tests: routing to the owning server only, unknown and unprefixed names, invalid arguments never reach the server, a down server gives `unavailable` while the others work, tool errors are `error` outcomes
- [x] 3.4 `python -m sentinela.gateway --check` and `make gateway-check` (status and tool count per server, non-zero exit when one is down)

## 4. Docs

- [x] 4.1 `docs/mcp/gateway.md` (what it does, the API, outcomes, the boundary checks, redaction, fallback, tracing, what it does not do); README architecture and layout; `docs/commands.md`; `docs/observability.md`

## 5. Verify on real data

- [x] 5.1 `make test` passes
- [x] 5.2 `make gateway-check` with the database up: three servers, their tool counts, exit 0
- [x] 5.3 With the real servers: one call per server through the gateway returns `ok` with citations; stop one server's process mid-run and check that its calls return `unavailable` while the other two still answer; check the `gateway.call` spans in Tempo

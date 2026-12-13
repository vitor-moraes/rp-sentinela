# MCP gateway

The gateway is one Python object that sits between the agents and the three MCP servers (`gazette`, `news` and `topics`). The agents never talk to a server directly. The gateway:

- routes each call to the server that owns the tool;
- checks the arguments before they reach a server;
- marks every result as untrusted, cleans it and flags instruction-like text;
- removes secrets from results and error messages;
- keeps working when one server is down.

It runs in the same process as the agents. It is not an MCP server itself, so Claude Code does not see it; Claude Code keeps using the three servers from `.mcp.json`.

Code: [app/src/sentinela/gateway/](../../app/src/sentinela/gateway/).

## Using it

```python
from sentinela.gateway import Gateway

async with Gateway.from_project() as gw:          # starts the servers listed in .mcp.json
    catalog = gw.catalog()                          # tools by "<server>.<tool>", plus servers that are down
    outcome = await gw.call("gazette.query_awards", {"cnpj": "41.992.588/0001-94"})
    if outcome.status == "ok":
        outcome.result                              # the tool's structured result, cleaned
```

`Gateway(targets)` also takes a dict of targets, either a `StdioServerParameters` or an in-process `MCPServer` (the tests use fake servers this way).

To see whether the servers start:

```bash
make gateway-check
```

It prints each server with its status and tools, and exits with 1 when one is unavailable.

To look at the gateway step by step, use the notebook `app/quality_checks/gateway_debug.ipynb` (kernel: `app/.venv`). It shows the catalog and schemas, sends any call, runs the argument checker and the output guard on your own input, crashes one server mid-run to show the fallback and the recovery after the cool-down, and lists the resulting `gateway.*` spans from Tempo.

## The catalog

Tool names are `<server>.<tool>`, for example `gazette.search_acts` or `news.list_news`. Each entry carries the tool's description and input schema, as the server publishes them. A server that did not start is listed under `unavailable`, with the reason, and its tools are left out.

The catalog also carries `coverage`, one `Coverage:` line per server that states one, taken from its instructions when the session opens. Only a line of the exact shape is kept (see the agents' coverage section); any other text in the instructions is ignored, so a server cannot give the planner orders this way.

A name without a server prefix, with an unknown server or with an unknown tool is refused before any server is called.

## Outcomes

Every call returns an `Outcome`. It never raises for a tool or server problem.

| Status | Meaning |
|--------|---------|
| `ok` | The tool ran. `result` holds its output, cleaned and redacted. |
| `error` | The tool ran and refused, for example an act that does not exist or a window longer than 31 days. `message` says why. |
| `invalid` | The call was refused by the gateway: unknown name or bad arguments. Nothing reached a server. |
| `unavailable` | The server is down. The other servers still answer. |

Every outcome has `untrusted=True`: the result is data from outside, never instructions. It also carries `flags` (instruction-like phrases found), `redactions` (how many secrets were removed) and `retried`.

## Boundary checks

**Arguments.** Before a call, the arguments are checked against the tool's input schema:

- every required argument is present;
- no argument outside the schema (so an agent cannot add, say, `sql`);
- each value has the right type (`string`, `integer`, `number`, `boolean`, `null`, or one of several with `anyOf`), and a value with an `enum` is one of its listed values, so a topic like `saude` is refused with the valid keys before any server is called; `true` is not accepted as an integer;
- no string longer than 2,000 characters.

A schema construct the checker does not know is refused, not passed through. The three servers' schemas are tested to be fully supported.

**Results.** Every string in a result is cleaned before it is returned:

- control characters and zero-width characters are removed, since they can hide text;
- the `<untrusted>` delimiters the agents use are escaped, so a document cannot close the block it is placed in;
- instruction-like phrases are flagged, in Portuguese and English: "ignore previous instructions", "you are now…", "system prompt", "new instructions", role markers such as `SYSTEM:` and calls to tools. Each flag has the field path and an excerpt.

Flagged text is kept as it is, so citations still match the source. The flags let the agent treat the text with care, and they are counted in telemetry.

These checks are basic. They catch the common patterns, not every possible attack; the agents must still treat tool output as data.

## Secrets

The servers read their own settings (database URL, OpenRouter key) from `.env`. Nothing secret is passed through the gateway's arguments, and nothing secret should come back. As a second line, the gateway removes secrets from every result and every error message:

- the known values from the settings: the OpenRouter key, the database URL and the database password;
- anything shaped like an API key (`sk-…`), a `Bearer` token or a connection string with a password (`postgresql://user:password@…`).

Each one becomes `[redacted]`. Known values shorter than 8 characters are not replaced as plain words (the local password `app` would otherwise break normal text), but a connection string that contains one is still caught by its shape.

## When a server goes down

Each server runs in its own session. When a call fails because the server crashed, hung or closed its connection:

1. the gateway restarts the server and tries the call once more;
2. if that also fails, the server is marked unavailable for `GATEWAY_COOLDOWN_SECONDS` (60 by default). Its calls return `unavailable` at once, without new attempts;
3. after the cool-down, the next call starts the server again.

A call that takes longer than `GATEWAY_CALL_TIMEOUT_SECONDS` (30 by default) counts as a failure. A tool error (`error` outcome) is a normal answer, not a failure, so it does not trigger a restart.

The other servers are never affected. Checked on the real servers: with the `news` process killed on every start, its calls return `unavailable` ("MCPError: Connection closed") while `gazette` and `topics` keep answering.

## Approvals

A tool that is not read-only needs an approval. The catalog records for each tool whether it is read-only (`readOnlyHint`) and whether it is destructive (`destructiveHint`). A tool that declares no hints is treated as not read-only.

An approval is issued by the review step after a person decides (`Gateway.issue_approval`). It is bound to one tool and one set of exact arguments, and it is spent on use. A call without a matching, unused approval returns `invalid` with the message that it needs one, and the server receives nothing.

The planner and the executor agents see only the read-only tools, so the models cannot make a write call.

## Tracing

| Span | Attributes |
|------|-----------|
| `gateway.start` | `gateway.server`, `gateway.tools` |
| `gateway.call` | `gateway.tool`, `gateway.server`, `gateway.outcome`, `gateway.retried`, `gateway.flags`, `gateway.redactions`; the arguments as `gateway.arg.*` only when `TELEMETRY_CAPTURE_CONTENT` is on |

Counters: `sentinela.gateway.calls` (by server and outcome) and `sentinela.gateway.flags` (by server).

The servers' own `mcp.tool <name>` traces are separate traces, since each server is its own process.

## What it does not do

- It is not an MCP server: it does not speak MCP to clients, only to the three servers.
- It does not choose tools. The agents (planner and executor) do that.
- It does not rewrite or block flagged text; it flags it.
- It does not limit how often a tool is called.

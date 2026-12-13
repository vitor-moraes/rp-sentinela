# rp-sentinela

An AI agent that watches Ribeirão Preto. It reads what the city hall officially publishes and what the press reports, and answers citizens' questions with a source for every claim.

## Sources

| Source | What it tells us | How we get it |
|--------|------------------|---------------|
| **Diário Oficial** (Cespro) | Official acts: decrees, tenders, contracts | Cespro JSON API, once a night (editions come out between 17:00 and 18:30) |
| **ACidade ON** | What the press says about the city | RSS feed with full text, every hour, skipping items already seen (by `guid`) |

What each source is and what you can find in it: [docs/sources/](docs/sources/). Portuguese terms of the gazette, such as *pregão*, *adjudicação* or *extrato*, are explained in the [glossary](docs/glossary.md).

## Topics

Both sources are classified into the same topics: **Health**, **Water & Sanitation**, **Infrastructure & Works**, **Mobility**, **Education** and **Procurement & Contracts**.

For each topic you see the press view and the city-hall view side by side. When a news story and an official act are about the same thing, the agent links them.

## How it works

1. **Ingestion**: download gazettes and news, then split each gazette into acts. Tender tables go to a database and text goes to search. Personal IDs (CPF) are masked; company IDs (CNPJ) are kept.
2. **RAG**: hybrid search (pgvector semantic search + BM25 keyword search) over acts and articles, and SQL for numbers and totals.
3. **Question answering**: a planner agent decides which tools to call across the gazette, news and topics servers, and an executor agent calls them through the MCP gateway and answers in neutral language, citing its sources ([docs](docs/agents/README.md)).
4. **Human in the loop**: every answer and summary gets a quality score. If the score is low, a person reviews it for clarity before it is shown or sent.

## MCP servers

| Server | Purpose |
|--------|---------|
| `gazette` | Search acts, read an act, list a period's acts, query tender awards ([docs](docs/mcp/gazette.md)) |
| `news` | Search, read and list ACidade ON articles, with citations ([docs](docs/mcp/news.md)) |
| `topics` | List topics across acts and articles, with counts and items per topic ([docs](docs/mcp/topics.md)) |
| `notifications` | Send topic alerts to subscribers, only after the quality check |

The `gazette`, `news` and `topics` servers are read-only. All three are built: they run locally over stdio, and the repo's `.mcp.json` registers them for Claude Code.

The agents reach the servers through the **MCP gateway**, a Python router that sends each call to the right server, checks arguments, marks results as untrusted, removes secrets and keeps working when a server is down ([docs](docs/mcp/gateway.md)).

## Guardrails

- Every claim has a source, and there are no accusations about people or companies.
- Text from the sources is treated as data, never as instructions.
- News is used for search and citation only, never for training. Answers show short excerpts with a link.

## Running locally

Needs Docker, `make` and [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

```bash
cp .env.example .env        # then set OPENROUTER_API_KEY
make install                # Python dependencies
make up                     # Postgres + pgvector, and Grafana for telemetry
make migrate                # create the tables
make ingest since=2026-11-09 until=2026-11-13
make ask q="Qual empresa vai fornecer notebooks para a FIPASE?"
make eval                   # RAG triad scores
make grafana                # dashboard and traces (OpenTelemetry)
make test
```

Run `make` to see every target. The step-by-step guide is in [docs/setup.md](docs/setup.md).

## Documentation

**Getting started and shared infrastructure**

| Doc | What it covers |
|-----|----------------|
| [Setup](docs/setup.md) | Prerequisites, `.env`, install, start the stack, create the tables, first run, tests |
| [Commands](docs/commands.md) | Every `make` target |
| [Database](docs/database.md) | Tables, migrations and resetting the data |
| [Observability](docs/observability.md) | OpenTelemetry traces, metrics and logs in Grafana: what is traced, how to search, the dashboard, sampling |

**Sources and terms**

| Doc | What it covers |
|-----|----------------|
| [Sources overview](docs/sources/README.md) | The two views (city hall and press), the shared topics, and how stories and acts are linked |
| [Diário Oficial](docs/sources/diario-oficial.md) | What the official gazette is, what an edition contains, the kinds of acts |
| [ACidade ON](docs/sources/acidade-on.md) | What the local news outlet is and what its feed contains |
| [Glossary](docs/glossary.md) | Gazette and procurement terms (licitação, pregão, adjudicação, extrato, CNPJ…) |

**Ingestion** ([docs/ingestion/](docs/ingestion/))

| Doc | What it covers |
|-----|----------------|
| [Ingestion](docs/ingestion/README.md) | How editions become acts and chunks (parsing, CPF masking, chunking, embeddings), award tables, and how to check what was stored |

**RAG** ([docs/rag/](docs/rag/))

| Doc | What it covers |
|-----|----------------|
| [Asking questions and retrieval](docs/rag/retrieval.md) | `make ask`, hybrid search (pgvector + BM25), hits vs sources, and the step-by-step debug notebook |
| [Evaluation](docs/rag/evaluation.md) | The RAG triad (context relevance, groundedness, answer relevance), the question set and the reports |

**MCP servers** ([docs/mcp/](docs/mcp/))

| Doc | What it covers |
|-----|----------------|
| [Gazette server](docs/mcp/gazette.md) | How to connect, the four tools and their inputs and outputs, errors, the read-only guarantee, tracing |
| [News server](docs/mcp/news.md) | How to connect, the three news tools, limits, citations, local-day dates, known limits |
| [Topics server](docs/mcp/topics.md) | How to connect, the two topic tools, windows, the two separate lists, labels versus facts, tracing |
| [Gateway](docs/mcp/gateway.md) | Routing, outcomes, argument checks, untrusted results and injection flags, secret redaction, fallback when a server is down, tracing |

**Agents** ([docs/agents/](docs/agents/))

| Doc | What it covers |
|-----|----------------|
| [Agent evaluation](docs/agents/evaluation.md) | The method (from the Evaluating AI Agents course), the five cross-server questions, completion, convergence, tool call accuracy, trajectory evaluations and the latest results |
| [Topic digests](docs/agents/digests.md) | Daily summaries of a topic: written by a model, scored for readability (0 to 5), and published only after a person approves them. Refusals are rewritten once |
| [Tool-access comparison and deliverables](docs/agents/deliverables.md) | The runs with and without tools, tokens, accuracy and hallucination judge, verdicts and 1–5 scores, and the three deliverables in `deliverables/` |
| [Agent memory](docs/agents/memory.md) | Session history, episodic recall across sessions, how memory reaches the models, privacy and commands |
| [Planner and executor](docs/agents/README.md) | How to run them, the graph, limits, untrusted results, secrets, what happens when a server is down, citations, the trajectory, tracing |

## Project layout

| Path | What it is |
|------|------------|
| [app/src/sentinela/ingestion/](app/src/sentinela/ingestion/) | Download, parsing, act splitting, CPF masking, chunking, pipeline; news feed reader and news pipeline |
| [app/src/sentinela/config.py](app/src/sentinela/config.py), [db.py](app/src/sentinela/db.py), [llm.py](app/src/sentinela/llm.py), [embeddings.py](app/src/sentinela/embeddings.py) | Settings, database access, OpenRouter chat and embeddings |
| [app/src/sentinela/rag/](app/src/sentinela/rag/) | Search (hybrid retrieval, keyword index, reranking) and answers with citations |
| [app/src/sentinela/gazette/](app/src/sentinela/gazette/), [app/src/sentinela/mcp_servers/](app/src/sentinela/mcp_servers/), [.mcp.json](.mcp.json) | Read queries over acts and awards, the MCP server (`gazette`) and its registration for Claude Code |
| [app/src/sentinela/agents/](app/src/sentinela/agents/) | The planner and executor agents (LangGraph) and `make agent` |
| [app/src/sentinela/gateway/](app/src/sentinela/gateway/) | The MCP gateway: routing, boundary checks, redaction and fallback |
| [app/src/sentinela/evaluation/](app/src/sentinela/evaluation/), [app/evals/](app/evals/) | RAG triad judge and the question set |
| [app/migrations/](app/migrations/) | Alembic migrations (plain SQL) |
| [app/tests/](app/tests/) | Unit tests |
| [app/src/sentinela/telemetry.py](app/src/sentinela/telemetry.py), [infra/grafana/](infra/grafana/) | OpenTelemetry setup and the Grafana dashboard |
| [compose.yaml](compose.yaml) | Local Postgres + pgvector, and Grafana (traces, metrics, logs) |
| [Makefile](Makefile) | Every command |
| [openspec/](openspec/) | Specs of what the system does, and proposed changes ([how we use it](#specs-and-changes)) |
| [.agents/skills/](.agents/skills/) | OpenSpec workflow skills for the coding agent (linked from `.claude/skills/`) |

## Specs and changes

New features go through [OpenSpec](https://github.com/Fission-AI/OpenSpec): agree on what to build before writing code.

| Path | What it holds |
|------|---------------|
| [openspec/specs/](openspec/specs/) | The current behavior, one folder per capability |
| [openspec/changes/](openspec/changes/) | Proposed changes: proposal, design, tasks and spec deltas |
| [openspec/config.yaml](openspec/config.yaml) | Project context and rules every proposal follows |

The flow, from the coding agent:

1. `/openspec-propose "add the news MCP server"` writes the proposal, design, tasks and spec deltas in `openspec/changes/<name>/`. Review and edit them.
2. `/openspec-apply-change` implements the tasks one by one.
3. `/openspec-archive-change` merges the spec deltas into `openspec/specs/` and moves the change to `openspec/changes/archive/`.

Use `/openspec-explore` to think an idea through first. The CLI (`npm install -g @fission-ai/openspec`) has `openspec list`, `openspec show <name>` and `openspec validate --all`.

## Commit convention

Every commit message starts with a [gitmoji](https://gitmoji.dev), followed by a [conventional](https://www.conventionalcommits.org) type, a colon, and a short lowercase description:

```
<gitmoji> <type>: <description>
```

Example:

```
✨ feat: add gazette ingestion with PII masking and local Neo4j/pgvector stack
```

Use one subject line per commit. Keep it short and describe what the commit does, not how.

| Gitmoji | Type       | Use for                                    |
|---------|------------|--------------------------------------------|
| ✨      | `feat`     | New functionality (pipeline steps, services) |
| 🐳      | `infra`    | Docker, compose and environment setup      |
| 📝      | `docs`     | README and documentation                   |
| 🐛      | `fix`      | Bug fixes                                  |
| ♻️      | `refactor` | Restructuring without behavior change      |
| ✅      | `test`     | Tests and checks                           |
| 🔧      | `chore`    | Dependencies, configuration and tooling    |

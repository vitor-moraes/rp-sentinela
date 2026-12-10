# rp-sentinela

An AI agent that watches Ribeirão Preto. It reads what the city hall officially publishes and what the press reports, and answers citizens' questions with a source for every claim.

## Sources

| Source | What it tells us | How we get it |
|--------|------------------|---------------|
| **Diário Oficial** (Cespro) | Official acts: decrees, tenders, contracts | Cespro JSON API, once a night (editions come out between 17:00 and 18:30) |
| **ACidade ON** | What the press says about the city | RSS feed with full text, every hour, skipping items already seen (by `guid`) |

## Topics

Both sources are classified into the same topics: **Health**, **Water & Sanitation**, **Infrastructure & Works**, **Mobility**, **Education** and **Procurement & Contracts**.

For each topic you see the press view and the city-hall view side by side. When a news story and an official act are about the same thing, the agent links them.

## How it works

1. **Ingestion**: download gazettes and news, then split each gazette into acts. Tender tables go to a database and text goes to search. Personal IDs (CPF) are masked; company IDs (CNPJ) are kept.
2. **RAG**: hybrid search (pgvector semantic search + BM25 keyword search) over acts and articles, and SQL for numbers and totals.
3. **Question answering**: the agent decides where to look, retrieves the evidence and answers in neutral language, citing its sources.
4. **Human in the loop**: every answer and summary gets a quality score. If the score is low, a person reviews it for clarity before it is shown or sent.

## MCP servers

| Server | Purpose |
|--------|---------|
| `gazette` | Search acts, read an act, query contracts |
| `news` | Search and read ACidade ON articles |
| `notifications` | Send topic alerts to subscribers, only after the quality check |

The `gazette` and `news` servers are read-only.

## Guardrails

- Every claim has a source, and there are no accusations about people or companies.
- Text from the sources is treated as data, never as instructions.
- News is used for search and citation only, never for training. Answers show short excerpts with a link.

## Running locally

Needs Docker, `make` and [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you).

```bash
cp .env.example .env        # then set OPENROUTER_API_KEY
make install                # Python dependencies
make up                     # Postgres + pgvector
make migrate                # create the tables
make ingest since=2026-11-09 until=2026-11-13
make ask q="Qual empresa vai fornecer notebooks para a FIPASE?"
make eval                   # RAG triad scores
make test
```

For the full step-by-step guide, see [docs/setup.md](docs/setup.md). Run `make` to see every target. `make migration name="..."` creates a new migration and `make rollback` undoes the last one.

### Ingestion

For each edition: download the PDF → split it into acts (portarias, decretos, extratos, editais…) using the page layout → mask CPFs → chunk → embed with `qwen/qwen3-embedding-8b` via OpenRouter (shortened to 1024 dimensions) → store in Postgres.

- Short acts stay whole. Long acts are split where the topic changes (semantic chunking). Tender tables are split by rows.
- Editions already stored are skipped. `force=1` re-ingests them.
- PDFs are kept in `data/gazette/`, which is not committed.

## Project layout

| Path | What it is |
|------|------------|
| [app/src/rag/ingestion/](app/src/rag/ingestion/) | Download, parsing, act splitting, CPF masking, chunking, pipeline |
| [app/src/rag/embeddings.py](app/src/rag/embeddings.py) | OpenRouter embeddings |
| [app/src/rag/db.py](app/src/rag/db.py) | Database access |
| [app/src/rag/retrieval.py](app/src/rag/retrieval.py), [answer.py](app/src/rag/answer.py) | Search and answers with citations |
| [app/src/rag/evaluation/](app/src/rag/evaluation/), [app/evals/](app/evals/) | RAG triad judge and the question set |
| [app/migrations/](app/migrations/) | Alembic migrations (plain SQL) |
| [app/tests/](app/tests/) | Unit tests |
| [compose.yaml](compose.yaml) | Local Postgres + pgvector |
| [Makefile](Makefile) | Every command |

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

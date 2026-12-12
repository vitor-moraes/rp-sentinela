# Setup

From a fresh clone to a running stack: dependencies, database, Grafana and tables. When it's done, continue with [ingestion](ingestion/README.md).

## 1. Prerequisites

| Tool | Why | Check |
|------|-----|-------|
| Docker + Docker Compose | Runs Postgres with pgvector, and the telemetry stack (Grafana) | `docker compose version` |
| GNU Make | Runs every project command | `make --version` |
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.12 and the dependencies | `uv --version` |
| OpenRouter API key | Creates the embeddings | [openrouter.ai/keys](https://openrouter.ai/keys) |

You don't need to install Python yourself: uv downloads the right version.

## 2. Configure the environment

From the repository root:

```bash
cp .env.example .env
```

Open `.env` and set your key:

```dotenv
OPENROUTER_API_KEY=sk-or-...
```

The other values already work for local development:

| Variable | Default | Notes |
|----------|---------|-------|
| `PROJECT_NAME` | `rp-sentinela` | Name of this deployment: the Docker Compose project, the Grafana dashboard folder, the service name on traces and metrics, and the HTTP User-Agent. Changing it in an existing `.env` makes Compose use new, empty volumes |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `app` | The database docker compose creates. Applied only to a new database volume (`make db-reset`) |
| `POSTGRES_PORT` | `5432` | Change it if the port is already in use |
| `DATABASE_URL` | `postgresql://app:app@localhost:5432/app` | Used by the app and by the migrations. Keep it in sync with the four values above |
| `EMBEDDING_MODEL` | `qwen/qwen3-embedding-8b` | Any embedding model on OpenRouter with at least 1024 dimensions |
| `EMBEDDING_DIM` | `1024` | Must match the `vector(1024)` column in the migrations |
| `CHAT_MODEL` | `anthropic/claude-haiku-5.5` | Writes the answers |
| `JUDGE_MODEL` | `anthropic/claude-haiku-5.5` | Scores the answers in `make eval` |
| `RETRIEVAL_K` | `8` | How many chunks each question retrieves (then grouped into acts) |
| `RETRIEVAL_MODE` | `hybrid` | `hybrid` (semantic + BM25 keyword search) or `vector` (semantic only) |
| `TELEMETRY_ENABLED` | `true` | Send traces, metrics and logs to Grafana ([observability](observability.md)) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4318` | Where they are sent (the `otel` container) |
| `TELEMETRY_CAPTURE_CONTENT` | `true` | Record question and answer text on traces. `false` keeps text out; tokens, costs and IDs are always recorded |
| `GRAFANA_PORT` | `3000` | Port of the Grafana UI |

`.env` is in `.gitignore`. Never commit it.

## 3. Install the dependencies

```bash
make install
```

This creates `app/.venv` with Python 3.12 and every package from `app/uv.lock`.

If you pulled the rename from `rag` to `sentinela`, run `make install` again: until you do, the old `rag` package stays installed in `app/.venv`.

## 4. Start the database and Grafana

```bash
make up
```

This starts two containers and waits until both are healthy:

- `db`: `pgvector/pgvector:pg17`, the database.
- `otel`: `grafana/otel-lgtm`, which receives the traces, metrics and logs and shows them in Grafana on <http://localhost:3000> (user `admin`, password `admin`). See [observability](observability.md).

Both keep their data in Docker volumes, so it survives `make down`.

## 5. Create the tables

```bash
make migrate
```

This applies the Alembic migrations in `app/migrations/versions/`. To check, open `make psql` and run `\dt`. The tables are described in [database](database.md).

## 6. First run

```bash
make ingest since=2026-11-09 until=2026-11-13   # five editions, see ingestion/README.md
make ask q="Qual empresa vai fornecer notebooks para a FIPASE?"
make grafana                                    # where to see the trace
```

What each command does is in the docs listed in the [README](../README.md#documentation).

## 7. Run the tests

```bash
make test
```

The unit tests run offline. They need neither the database nor an API key.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `OPENROUTER_API_KEY is not set` | Set it in `.env` at the repository root (step 2). |
| `port is already allocated` on `make up` | Another Postgres is using 5432. Set `POSTGRES_PORT=5433` in `.env` and change `DATABASE_URL` to `localhost:5433`. |
| `connection refused` on `make migrate` or `make ingest` | The database is not running: `make up`. |
| `relation "editions" does not exist` | The tables were not created: `make migrate`. |
| `telemetry off: no collector at http://localhost:4318` | The `otel` container is not running: `make up`. The command still works, without traces. |

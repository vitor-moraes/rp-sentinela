# Commands

Every command runs from the repository root. `make` alone lists them.

| Command | What it does |
|---------|--------------|
| `make` | Lists every target |
| `make up` / `make down` | Start or stop the database and Grafana (data is kept) |
| `make logs` / `make logs-otel` | Follow the database or the telemetry stack logs |
| `make grafana` | Print the dashboard URL |
| `make psql` | Open a SQL shell |
| `make db-reset` | **Delete all data**, then start the database again and migrate |
| `make migration name="add topics"` | Create a new migration file in `app/migrations/versions/` |
| `make migrate` | Apply the pending migrations |
| `make rollback` | Undo the last migration |
| `make ingest since=... [until=...] [force=1]` | Ingest editions |
| `make ask q="..." [k=8] [mode=hybrid\|vector]` | Ask one question and get an answer with sources |
| `make eval [k=8] [mode=hybrid\|vector]` | Score the question set on the RAG triad |

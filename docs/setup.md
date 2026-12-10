# Setup and ingestion tutorial

This guide takes you from a fresh clone to Diário Oficial editions stored in Postgres + pgvector, ready to be searched.

## 1. Prerequisites

| Tool | Why | Check |
|------|-----|-------|
| Docker + Docker Compose | Runs Postgres with pgvector | `docker compose version` |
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
| `POSTGRES_PORT` | `5432` | Change it if the port is already in use, and update `DATABASE_URL` to match |
| `DATABASE_URL` | `postgresql://sentinela:sentinela@localhost:5432/sentinela` | Used by the app and by the migrations |
| `EMBEDDING_MODEL` | `qwen/qwen3-embedding-8b` | Any embedding model on OpenRouter with at least 1024 dimensions |
| `EMBEDDING_DIM` | `1024` | Must match the `vector(1024)` column in the migrations |
| `CHAT_MODEL` | `anthropic/claude-haiku-5.5` | Writes the answers |
| `JUDGE_MODEL` | `anthropic/claude-haiku-5.5` | Scores the answers in `make eval` |
| `RETRIEVAL_K` | `5` | How many chunks each question retrieves |

`.env` is in `.gitignore`. Never commit it.

## 3. Install the dependencies

```bash
make install
```

This creates `app/.venv` with Python 3.12 and every package from `app/uv.lock`.

## 4. Start the database

```bash
make up
```

This starts the `pgvector/pgvector:pg17` container and waits until it is healthy. The data is kept in a Docker volume, so it survives `make down`.

## 5. Create the tables

```bash
make migrate
```

This applies the Alembic migrations in `app/migrations/versions/`. The first migration creates:

| Table | One row per | Main columns |
|-------|-------------|--------------|
| `editions` | gazette edition | `cespro_id`, `number`, `published_on`, `pdf_path` |
| `acts` | act inside an edition (portaria, decreto, extrato, edital…) | `act_type`, `title`, `department`, `page_start`, `content` |
| `chunks` | piece of an act, used for search | `content`, `embedding vector(1024)` with an HNSW cosine index |

To check, open `make psql` and run `\dt`.

## 6. Ingest editions

```bash
make ingest since=2026-11-10                      # one day
make ingest since=2026-11-09 until=2026-11-13     # a date range
```

For each edition, the pipeline:

1. Downloads the PDF from the Cespro portal into `data/gazette/YYYY/MM/<id>.pdf`.
2. Reads the PDF and splits it into acts, using the headings' font and position.
3. Masks CPF numbers, both full and partially hidden ones, as `[CPF]`. CNPJs are kept.
4. Splits each act into chunks. Short acts stay whole, long acts are split where the topic changes, and tender tables are split by rows.
5. Creates the embeddings through OpenRouter and stores the edition, its acts and its chunks in one transaction.

You will see one line per edition:

```
ingested 2026-11-10 #12.518 (76981): 45 acts, 65 chunks in 12.3s
```

Notes:

- Running the same command again skips the editions that are already stored. To rebuild them, add `force=1`.
- There are no editions on weekends and holidays. The daily edition comes out between 17:00 and 18:30.
- If one edition fails, nothing from that edition is saved, and the other editions still run. The command then exits with an error.

## 7. Check the result

Open a database shell:

```bash
make psql
```

Then try these queries:

```sql
-- How much was ingested
SELECT e.published_on, e.number, count(DISTINCT a.id) AS acts, count(c.id) AS chunks
FROM editions e
JOIN acts a ON a.edition_id = e.cespro_id
JOIN chunks c ON c.act_id = a.id
GROUP BY 1, 2
ORDER BY 1;

-- What kinds of acts were found
SELECT act_type, count(*) FROM acts GROUP BY 1 ORDER BY 2 DESC;

-- Read one act
SELECT title, department, content FROM acts WHERE act_type = 'decreto' LIMIT 1;
```

To try a semantic search from Python:

```bash
cd app && uv run python - <<'EOF'
from rag import db
from rag.embeddings import OpenRouterEmbeddings

query = OpenRouterEmbeddings().embed_array(["contrato de manutenção de áreas verdes"])[0]
with db.connect() as conn:
    rows = conn.execute(
        """
        SELECT a.title, round((1 - (c.embedding <=> %s))::numeric, 3) AS score, left(c.content, 120)
        FROM chunks c JOIN acts a ON a.id = c.act_id
        ORDER BY c.embedding <=> %s
        LIMIT 5
        """,
        (query, query),
    ).fetchall()
for title, score, text in rows:
    print(score, title, "|", text.replace("\n", " "))
EOF
```

## 8. Ask a question

```bash
make ask q="Quem foi nomeado Gerente de Gestão Democrática da Secretaria de Educação?"
```

The system finds the 5 most similar chunks (`k=8` to change it), and `CHAT_MODEL` writes an answer using only those chunks, citing them as `[1]`, `[2]`… The sources are listed below the answer, with `*` on the ones it cited. If the chunks don't hold the answer, it replies *"Não encontrei essa informação nas fontes disponíveis."*

For a closer look at what search returns, without an answer, use the notebook `app/quality_checks/semantic_search.ipynb`.

## 9. Evaluate (RAG triad)

```bash
make eval
```

This runs every question in `app/evals/questions.yaml`: retrieve, answer, then a judge model (`JUDGE_MODEL`) scores each answer from 0 to 1 on three metrics:

| Metric | Question it answers | How it is scored |
|--------|---------------------|------------------|
| **Context relevance** | Are the retrieved chunks about the question? | Share of the `k` chunks the judge marks as relevant. With one relevant act and `k=5`, the best possible is 0.2, so read it as precision. |
| **Groundedness** | Is every claim in the answer backed by the chunks? | The judge lists the answer's claims and checks each one. An honest "not found" counts as grounded. |
| **Answer relevance** | Does the answer address the question? | The judge's rating from 1 to 5, mapped to 0–1. |

It also checks, without a judge:

- `act@k`: the position of the act that holds the answer in the results (`-` means it was not retrieved).
- Abstention: unanswerable questions should get "not found", and answerable ones should not.

The table goes to the terminal, and the full run is saved to `app/evals/reports/<timestamp>.json` (not committed). The file holds the chunks, the answers, the scores and the judge's reasons.

**Check the judge before trusting the numbers.** Read a few results in the report and decide for yourself whether the scores make sense. This matters even more when the judge is the same model as the one answering.

To add a question, append to `questions.yaml`. Give the act that holds the answer as `expected_act` (date, title and a phrase from its text), or set `answerable: false`.

## 10. Run the tests

```bash
make test
```

The unit tests run offline. They need neither the database nor an API key.

## Everyday commands

| Command | What it does |
|---------|--------------|
| `make` | Lists every target |
| `make up` / `make down` | Start or stop the database (data is kept) |
| `make logs` | Follow the database logs |
| `make psql` | Open a SQL shell |
| `make db-reset` | **Delete all data**, then start the database again and migrate |
| `make migration name="add topics"` | Create a new migration file in `app/migrations/versions/` |
| `make migrate` | Apply the pending migrations |
| `make rollback` | Undo the last migration |
| `make ingest since=... [until=...] [force=1]` | Ingest editions |
| `make ask q="..." [k=5]` | Ask one question and get an answer with sources |
| `make eval [k=5]` | Score the question set on the RAG triad |

## Changing the database schema

Never edit a migration that has already been applied. Create a new one instead:

```bash
make migration name="add topic to chunks"
```

Then fill in `upgrade()` and `downgrade()` in the new file with plain SQL:

```python
def upgrade() -> None:
    op.execute("ALTER TABLE chunks ADD COLUMN topic text")


def downgrade() -> None:
    op.execute("ALTER TABLE chunks DROP COLUMN topic")
```

Apply it with `make migrate`, and check that `make rollback` followed by `make migrate` also works.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `OPENROUTER_API_KEY is not set` | Set it in `.env` at the repository root (step 2). |
| `port is already allocated` on `make up` | Another Postgres is using 5432. Set `POSTGRES_PORT=5433` in `.env` and change `DATABASE_URL` to `localhost:5433`. |
| `connection refused` on `make migrate` or `make ingest` | The database is not running: `make up`. |
| `relation "editions" does not exist` | The tables were not created: `make migrate`. |
| `no editions found` / nothing ingested | The date is a weekend or holiday, or today's edition is not out yet (it comes out between 17:00 and 18:30). |
| `expected a PDF` error for one edition | The Dropbox link failed. Run the same command again later; the editions already stored are skipped. |
| You changed `EMBEDDING_MODEL` or `EMBEDDING_DIM` | Old and new vectors can't be compared. Re-ingest everything with `force=1`, and if the dimension changed, add a migration that changes the `vector(N)` column. |

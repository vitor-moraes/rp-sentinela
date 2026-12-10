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
| `RETRIEVAL_K` | `8` | How many chunks each question retrieves (then grouped into acts) |
| `RETRIEVAL_MODE` | `hybrid` | `hybrid` (semantic + BM25 keyword search) or `vector` (semantic only) |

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

`CHAT_MODEL` answers using only what retrieval finds, citing it as `[1]`, `[2]`… The sources are listed below the answer, with `*` on the ones it cited. If they don't hold the answer, it replies *"Não encontrei essa informação nas fontes disponíveis."*

### How retrieval works

Retrieval searches small pieces (chunks), but the answer model sees whole acts:

- **Hit**: one chunk returned by search. Search works best on small pieces.
- **Source**: one act, built from its hits, as shown to the answer model. A small act (up to 3,000 characters) is sent whole. A big act is sent as its header (title, number, object), the list of all its suppliers if it is a tender award, and the matched chunks, with `[...]` wherever text was left out. That way the model always knows which act a piece belongs to.

Search is **hybrid** by default. Two searches run and their rankings are merged:

| Search | How | Good at |
|--------|-----|---------|
| Semantic | pgvector, cosine distance between the question's embedding and each chunk's | Same meaning with different words ("roçada de gramados" ≈ "manutenção de áreas verdes") |
| Keyword | BM25 (`rank_bm25`) over all chunks, built in memory from the database and rebuilt after each ingest | Exact terms: CNPJs, "Pregão nº 0211/2026", contract numbers, supplier names |

Keyword matching ignores accents and word endings ("licitacao" = "licitação" = "licitações"). IDs match with or without punctuation. The two rankings are merged with Reciprocal Rank Fusion: each chunk scores `1/(60 + rank)` in each list. The top `k=8` chunks are kept and grouped into acts.

Options: `make ask q="..." k=12 mode=vector`. `mode=vector` turns keyword search off, which is useful for comparing.

To debug one question step by step, use the notebook `app/quality_checks/rag_debug.ipynb` (kernel: `app/.venv`). Set `QUESTION`, or `QUESTION_ID` to load one from `app/evals/questions.yaml`, then run the cells in order:

1. **Retrieval:** vector hits, BM25 tokens and hits, and the fused ranking with each chunk's rank in both lists (`MODE` sets the search type).
2. **Sources:** the hits grouped into acts, exactly as the answer model sees them, and whether the expected act was found.
3. **Generation:** the prompt size (`SHOW_PROMPT` prints it), the answer, its citations and token usage.
4. **Metrics:** context relevance, groundedness and answer relevance, with the judge's reasons.

## 9. Evaluate (RAG triad)

```bash
make eval
```

This runs every question in `app/evals/questions.yaml`: retrieve, answer, then a judge model (`JUDGE_MODEL`) scores each answer from 0 to 1 on three metrics:

| Metric | Question it answers | How it is scored |
|--------|---------------------|------------------|
| **Context relevance** | Are the retrieved acts about the question? | Share of the sources (acts) the judge marks as relevant. When only one act holds the answer, a low score just means the others were noise, so read it as precision. |
| **Groundedness** | Is every claim in the answer backed by the sources? | The judge lists the answer's claims and checks each one. An honest "not found" counts as grounded. |
| **Answer relevance** | Does the answer address the question? | The judge's rating from 1 to 5, mapped to 0–1. |

It also checks, without a judge:

- `act@`: the position of the act that holds the answer among the sources (`-` means it was not retrieved).
- Abstention: unanswerable questions should get "not found", and answerable ones should not.

To compare search types, run `make eval mode=vector` and `make eval mode=hybrid`. The table goes to the terminal, and the full run is saved to `app/evals/reports/<timestamp>-<mode>.json` (not committed). The file holds the sources, the answers, the scores and the judge's reasons.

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
| `make ask q="..." [k=8] [mode=hybrid\|vector]` | Ask one question and get an answer with sources |
| `make eval [k=8] [mode=hybrid\|vector]` | Score the question set on the RAG triad |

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

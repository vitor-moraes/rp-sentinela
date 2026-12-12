# Database

Postgres 17 with pgvector, started by `make up` (see [setup](setup.md)). The schema is created and changed only through Alembic migrations in `app/migrations/versions/`, written in plain SQL.

## Tables

| Table | One row per | Main columns |
|-------|-------------|--------------|
| `editions` | gazette edition | `cespro_id`, `number`, `published_on`, `pdf_path` |
| `acts` | act inside an edition (portaria, decreto, extrato, edital…) | `act_type`, `title`, `department`, `page_start`, `content` |
| `gazette_chunks` | piece of an act, used for search | `content`, `embedding vector(1024)` with an HNSW cosine index |
| `awards` | supplier of a tender award (EDITAL DE ADJUDICAÇÃO, the award notice), with its act | `supplier_name`, `cnpj` (14 digits), `total`, `tender_number`, `buyer`, `act_date`, `price_registration`, `totals_match` |
| `award_items` | one row of an award table (lot, item, quantity, unit price, total) | `award_id`, `lot`, `item`, `quantity`, `unit_price`, `total` |
| `digests` | a published topic summary | `topic`, `since_date`, `until_date`, `text`, `citations`, `score`, `failed`, `status` (`published` or `unpublished`), `unpublished_reason` |
| `digest_runs` | a digest run's state while it waits for review | `run_id`, `topic`, `status`, `score`, `failed`, `rewrites`, `articles` |
| `agent_episodes` | an answered agent turn, recalled by similarity in other sessions | `session_id`, `question`, `excerpt` (800 characters, CPF masked), `citations`, `embedding vector(1024)` with an HNSW cosine index |

The LangGraph checkpointer keeps each paused digest run's state, and each agent session's history (thread `agent:<id>`), in tables it creates itself (`checkpoints` and related). They are not in Alembic: the library owns their schema.

`awards.total` is the supplier's declared total (VALOR EMPRESA). Money columns are `numeric`, so sums match the gazette to the cent. Example queries are in [ingestion](ingestion/README.md#award-queries).

To look around, open `make psql` and run `\dt`. Useful queries are in [ingestion](ingestion/README.md#check-the-result).

## Changing the schema

Never edit a migration that has already been applied. Create a new one instead:

```bash
make migration name="add topic to gazette_chunks"
```

Then fill in `upgrade()` and `downgrade()` in the new file with plain SQL:

```python
def upgrade() -> None:
    op.execute("ALTER TABLE gazette_chunks ADD COLUMN topic text")

def downgrade() -> None:
    op.execute("ALTER TABLE gazette_chunks DROP COLUMN topic")
```

Apply it with `make migrate`, and check that `make rollback` followed by `make migrate` also works.

## Starting over

`make db-reset` **deletes all data**, starts the database again and applies every migration. Then re-ingest with `make ingest`.

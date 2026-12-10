# Database

Postgres 17 with pgvector, started by `make up` (see [setup](setup.md)). The schema is created and changed only through Alembic migrations in `app/migrations/versions/`, written in plain SQL.

## Tables

| Table | One row per | Main columns |
|-------|-------------|--------------|
| `editions` | gazette edition | `cespro_id`, `number`, `published_on`, `pdf_path` |
| `acts` | act inside an edition (portaria, decreto, extrato, edital…) | `act_type`, `title`, `department`, `page_start`, `content` |
| `chunks` | piece of an act, used for search | `content`, `embedding vector(1024)` with an HNSW cosine index |

To look around, open `make psql` and run `\dt`. Useful queries are in [ingestion](rag/ingestion.md#check-the-result).

## Changing the schema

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

## Starting over

`make db-reset` **deletes all data**, starts the database again and applies every migration. Then re-ingest with `make ingest`.

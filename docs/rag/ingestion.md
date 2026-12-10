# Ingestion

How Diário Oficial editions get into Postgres + pgvector. Needs the stack from [setup](../setup.md) running.

## Ingest editions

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

## Check the result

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

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `no editions found` / nothing ingested | The date is a weekend or holiday, or today's edition is not out yet (it comes out between 17:00 and 18:30). |
| `expected a PDF` error for one edition | The Dropbox link failed. Run the same command again later; the editions already stored are skipped. |
| You changed `EMBEDDING_MODEL` or `EMBEDDING_DIM` | Old and new vectors can't be compared. Re-ingest everything with `force=1`, and if the dimension changed, add a migration that changes the `vector(N)` column. |

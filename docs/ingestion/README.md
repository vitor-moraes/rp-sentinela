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
5. Labels each act with zero to six topics from a fixed list, through the model in `TOPIC_MODEL`. The topics are listed in [topics.py](../../app/src/sentinela/topics.py). An act that cannot be labeled after one retry is stored with no topics, and the log says why.
6. Creates the embeddings through OpenRouter and stores the edition, its acts and its chunks in one transaction.

Topic labels are set at ingestion only. Each act records the model and the topic list version it was labeled with (`acts.topics_model`, `acts.topics_version`), so a later change to the list can find the acts it affects.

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
JOIN gazette_chunks c ON c.act_id = a.id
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
from sentinela import db
from sentinela.embeddings import OpenRouterEmbeddings

query = OpenRouterEmbeddings().embed_array(["contrato de manutenção de áreas verdes"])[0]
with db.connect() as conn:
    rows = conn.execute(
        """
        SELECT a.title, round((1 - (c.embedding <=> %s))::numeric, 3) AS score, left(c.content, 120)
        FROM gazette_chunks c JOIN acts a ON a.id = c.act_id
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

## News articles (ACidade ON)

```bash
make ingest-news
```

The feed at `NEWS_FEED_URL` lists the latest stories, about 50 at a time. For each item:

1. Skips it if its feed `guid` is already stored, before any model call.
2. Removes HTML, scripts and styles from the body, and masks CPF numbers as `[CPF]`. CNPJs are kept.
3. Splits the text into chunks and creates the embeddings through OpenRouter.
4. Stores the article and its chunks in one transaction. A failed article is reported with its `guid` and the reason, and the run continues.

Site furniture lines are dropped before the text is stored: the "Leia mais" (read more) and "Veja também" (see also) blocks, photo credits (`Foto:`, photo), the tip-line sentence and the WordPress footer (`O post … apareceu primeiro em…`, the post first appeared on…). The rest of the story is kept as it is.

News articles are labeled with the same six topics as acts, with a press prompt, before each article is stored. Articles stored before that, or labeled with an older classifier version, are labeled in place by `make label-news`. If a site change adds a new footer pattern, add it to `drop_footer` and run `make reclean-news`, which updates only the articles that change.

Articles are stored without topic labels for now. The topic step will be added once the topic classification change is merged.

Notes:

- Only the latest stories are in the feed. An older story that has left the feed window is not ingested.
- If the feed cannot be read after one retry, the run exits with an error and stores nothing.

## Award tables

Tender award acts (EDITAL DE ADJUDICAÇÃO) also become rows in `awards` (one per winning supplier) and `award_items` (one per table row). Each row points to its act, so a figure can always be cited with the act's title, edition and page.

For each award, the pipeline stores:

- the tender details printed above the tables: modality, tender number (e.g. `0127/2026`), process number, object and buyer;
- the signing date, read from the closing line (`Ribeirão Preto, 09 de Novembro de 2026.`, the date format used in the gazette), which can be a few days before the edition;
- `price_registration`: true when the object starts with *Registro de preços* (price registration). Such totals are **maximums**, not payments: the city hall may buy less or nothing;
- the supplier's name, with any real CPF masked as `[CPF]`. A microempreendedor individual (MEI) keeps the number before its name, which is the root of its CNPJ, as printed. Its CNPJ is stored as 14 digits, along with its declared total (VALOR EMPRESA);
- `totals_match`: false when the item totals do not add up to that total. The award is still stored.

If an act's tables cannot be read cleanly (a supplier without rows, name or 14-digit CNPJ, or a row with an unexpected shape), the act is still stored and searchable, but none of its awards are. The log says why, and the ingestion dashboard counts the act as `failed`.

Existing editions get their awards by re-ingesting them with `force=1`.

### Award queries

```sql
-- Declared totals per supplier in one edition's tenders
SELECT a.supplier_name, a.cnpj, sum(a.total) AS total, count(*) AS tenders
FROM awards a JOIN editions e ON e.cespro_id = a.edition_id
WHERE e.published_on BETWEEN '2026-11-09' AND '2026-11-13'
GROUP BY a.supplier_name, a.cnpj
ORDER BY total DESC;

-- Awards by buyer, with the act they come from
SELECT a.buyer, a.tender_number, a.supplier_name, a.total, a.price_registration, e.number AS edition
FROM awards a JOIN editions e ON e.cespro_id = a.edition_id
WHERE a.buyer ILIKE '%EDUCAÇÃO%'
ORDER BY e.published_on;

-- The rows of one tender, supplier by supplier
SELECT a.supplier_name, i.lot, i.item, i.quantity, i.unit_price, i.total
FROM award_items i JOIN awards a ON a.id = i.award_id
WHERE a.tender_number = '0127/2026'
ORDER BY a.seq, i.seq;
```

Check that each award's items add up to its total:

```sql
SELECT a.id, a.total, sum(i.total) AS items_total
FROM awards a JOIN award_items i ON i.award_id = a.id
GROUP BY a.id, a.total
HAVING sum(i.total) <> a.total;   -- empty when every award adds up
```

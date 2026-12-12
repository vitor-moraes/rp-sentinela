# Design

## Context

See proposal.md for the motivation. The pieces that already exist:

- `tables.parse_award_tables(lines)` splits an act into `before` (title, pregão/process line, object, preamble), supplier `blocks` and `after` (closing date, failed lots, signer). Each `SupplierBlock` exposes `name`, `cnpj` (as printed), `total` (`Decimal`), `rows` (raw `" | "`-joined strings) and `totals_match`. It returns `None` when any block lacks rows, name or CNPJ.
- `pipeline._prepare` calls `restructure_awards`, counts blocks and mismatches, and drops the blocks. `_store` inserts edition → acts → chunks in the caller's transaction. `--force` deletes the edition first (`ON DELETE CASCADE` to acts and chunks).
- The 5 editions cached locally hold 7 award acts, 41 supplier blocks and 266 rows, with 0 total mismatches. All share the header `LOTE | ITEM | QTDE | MARCA | VALOR UNITÁRIO | TOTAL DO LOTE`; 169 rows have 6 cells and 97 have 5 (no brand). Pregão and process appear either on one line (`Pregão Eletrônico nº 0127/2026 - Processo nº 123742/2026`) or on two.

## Goals / Non-Goals

**Goals:**
- Keep the parsed award data that ingestion already computes, with no second parse of the PDF.
- A schema that the future `query_awards` MCP tool can sum and filter on (by CNPJ, supplier, buying body, date) with plain SQL.

**Non-Goals:**
- A general "procurement" model covering contracts, extratos and amendments. Those will get their own tables when their parser exists; `awards` is not meant to be generalized into them.
- Changing what goes into `acts.content` or the chunks. Search behaves exactly as today.

## Decisions

### Two tables: `awards` (one per supplier per act) and `award_items` (one per row)

```sql
CREATE TABLE awards (
    id              bigserial PRIMARY KEY,
    act_id          bigint NOT NULL REFERENCES acts (id) ON DELETE CASCADE,
    edition_id      text   NOT NULL REFERENCES editions (cespro_id) ON DELETE CASCADE,
    seq             integer NOT NULL,          -- block order inside the act
    modality        text,                      -- "Pregão Eletrônico"
    tender_number   text,                      -- "0127/2026"
    process_number  text,                      -- "123742/2026"
    object          text,
    buyer           text,                      -- "SECRETARIA MUNICIPAL DE EDUCAÇÃO"
    act_date        date,                      -- signing date from the closing line
    price_registration boolean NOT NULL,       -- object starts with "Registro de preços"
    supplier_name   text NOT NULL,             -- CPF-masked
    cnpj            char(14) NOT NULL,         -- digits only
    total           numeric(14,2),             -- declared VALOR EMPRESA
    totals_match    boolean NOT NULL,
    UNIQUE (act_id, seq)
);
CREATE INDEX awards_cnpj_idx ON awards (cnpj);
CREATE INDEX awards_edition_id_idx ON awards (edition_id);

CREATE TABLE award_items (
    id          bigserial PRIMARY KEY,
    award_id    bigint NOT NULL REFERENCES awards (id) ON DELETE CASCADE,
    seq         integer NOT NULL,              -- row order inside the block
    lot         integer NOT NULL,
    item        integer NOT NULL,
    quantity    numeric(18,4) NOT NULL,
    brand       text,
    unit_price  numeric(18,4) NOT NULL,
    total       numeric(14,2) NOT NULL,
    UNIQUE (award_id, seq)
);
```

- **Tender details denormalized on `awards`** rather than a separate `tenders` table: one act is one tender, so the details repeat only across that act's suppliers (about 6 rows on average). A third table would add a join to every query for no gain now. If contract extracts later need to reference a tender, a `tenders` table can be extracted then.
- **`edition_id` on `awards`** (as on `chunks`): date filters join `editions` directly, and deleting an edition cascades even though `acts` already does. Publication date is read from `editions`, not copied.
- **`numeric`, never float**, so sums match the gazette to the cent. Quantities and unit prices keep 4 decimals as printed (`10.600,0000`, `2,0600`).
- **`cnpj` as `char(14)` digits**: the gazette prints it with and without punctuation (and with the "CNP:" typo). Formatting is a display concern for the MCP tool.
- **`act_date` next to the publication date**: the closing line ("Ribeirão Preto, 09 de Novembro de 2026.") gives the signing date, usually one to a few days before the edition. Publication date stays in `editions` so the two are never confused. It lives on `awards` (not `acts`) because only award acts are parsed for it in this change; moving it to `acts` for every act type is a later, separate decision.
- **`price_registration` as a stored flag** rather than computed at query time: the MCP tool and the agents need it on every award query, and the rule ("object starts with Registro de preços", any case) belongs with the parser that already reads the object, where it is tested.
- **`seq` on items** instead of `UNIQUE (award_id, lot, item)`: nothing in the data guarantees lot/item pairs are unique within a block, and order is what the PDF shows.

Alternative considered: a single JSONB column on `acts`. Rejected because the point of this change is SQL sums and filters with indexes.

### Parsing: extend `tables.py`, no second pass

- Add a row parser to `tables.py`: split on `" | "`; the first two cells are lot and item, the last two are unit price and total, the third is quantity, and anything between quantity and unit price is the brand (absent in 5-cell rows). Rows with a different shape keep the existing behavior: `_is_row` already decides what a row is, so any row that reaches here has ≥ 3 cells and a money last cell. A row that does not fit the 5- or 6-cell shape makes the whole act produce no award records (logged), matching the "tables that do not parse cleanly" scenario.
- Add a header parser over `AwardTables.before`: regexes for `^(Pregão Eletrônico|Pregão Presencial|Concorrência|...) nº (\S+)`, `Processo nº (\S+)` (same or next line), and `Objeto:` followed by continuation lines up to the "O(s) Secretário(s) ... ADJUDICA" preamble. Buyer = text after the last `, para ` in the object, stripped of the trailing period, else empty.
- The award record builder lives in `app/src/rag/ingestion/awards.py`, not in `tables.py`: `tables.py` keeps the table layout parsing, `awards.py` turns it into records. `extract_awards` is all-or-nothing and returns a reason when an act produces no records.
- Add a closing-date parser over `AwardTables.after`: `Ribeirão Preto, (\d{1,2}) de (\w+) de (\d{4})`, with Portuguese month names matched case-insensitively. `after` can start with the failed-lots line, so search every line, not only the first.
- `restructure_awards` already returns the blocks; it will also need `before`. Return the `AwardTables` (or `None`) alongside the rendered lines so the pipeline gets both without parsing twice.

### Pipeline: carry awards on `PreparedAct`, store after the act

- `PreparedAct` gains `awards: list[AwardRecord]` (a plain dataclass with the columns above and its items, already CPF-masked and CNPJ-normalized). `_prepare` builds them from the parsed tables.
- `_store` calls `db.insert_awards(conn, edition_id, act_id, p.awards)` right after `insert_act`, inside the same transaction. Rollback and `--force` behavior come for free from the existing transaction and the cascades.
- `supplier_blocks` and `totals_mismatches` counters stay; add `awards` and `award_items` counts.

### Telemetry

- **Spans**: `prepare_acts` gets `rag.awards`, `rag.award_items` and `rag.award_acts_failed`. No new spans: extraction runs inside `prepare_acts`, inserts inside `store`.
- **Log**: the per-edition line adds award and item counts next to `supplier blocks`. A failed award act logs a warning with title, page and reason (no rows, missing name or CNPJ, unexpected row shape).
- **Metrics**, following the existing `rag.ingest.documents` and `rag.ingest.chunks` counters in `telemetry.py`:
  - `rag.ingest.award_acts` (counter, `{act}`), labels `rag.source` and `rag.outcome` = `parsed` | `failed`. Counted only for acts that have an award table header.
  - `rag.ingest.awards` (counter, `{award}`), label `rag.source`.
- **Dashboard**: one panel in the "Ingestion (make ingest)" row of `infra/grafana/dashboards/overview.json`, "Award acts by outcome", stacked by `rag_outcome`, using the same `max_over_time(...[$__range])` pattern as "Documents by status". A rising `failed` series means a new table layout.

"Failed" is decided by a header check that is wider than the parser: an act counts as an award act when any line matches the table header, so layouts the parser rejects are counted instead of silently ignored.

### Golden extraction set

- **Fixture**: `app/tests/fixtures/awards/<act>.txt` holds the act's lines as they come out of `split_acts` (CPF-masked), and `app/tests/fixtures/awards/golden.yaml` the expected records. The test reads the text, not the PDF, because `data/` is not in git and tests must run without the stack.
- **Acts**: four of the seven cached award acts: two-line pregão/process with a "remanescente" award (76903/22), one-line pregão with 5- and 6-cell rows and price registration (76981/21), direct purchase (76981/25), and failed lots with individuals printed with CPF prefixes (77125/31).
- **Expected values** come from the extraction of the fixture text, checked against the printed text before being saved: every item count equals the printed rows, every item total sums to VALOR EMPRESA, and every CNPJ appears in the printed act. The values are then a regression lock: they catch changes in extraction, not errors that the printed text itself would also show. A visual check of a few rows against the PDF is still recommended.
- **Individuals' CPF prefixes** are replaced by `[CPF]` in the fixture files, so the repository does not hold partial CPFs. The prefix rule is tested separately on raw names.
- **Test**: one parametrized test per act compares every field of every record and item; the failure message names act, field, expected and actual.
- A fixture helper script is not needed: the act text is copied once with a short snippet documented in the test module's docstring.

### Backfill by re-ingesting

Existing editions get their awards with `make ingest since=2026-11-09 until=2026-11-13 force=1`. A dedicated backfill that re-parses stored PDFs and matches acts by `(edition_id, seq)` would avoid re-embedding, but it relies on the act splitter giving the same `seq` as at ingest time, and there are only 5 editions today. Re-ingest is the simpler and always-correct path.

## Risks / Trade-offs

- [Only one table layout has been seen] → The parser is strict: any unexpected shape yields no awards for that act, the act itself is still stored, and the log says why. `rag.supplier_blocks` vs `rag.awards` on the span shows the gap.
- [Object text spans lines and may be cut by a page break] → Join continuation lines until the preamble; store the full text; leave `buyer` empty when the ending does not match. Tests use the real line splits seen in the cached editions.
- [Re-ingest calls the embedding API again] → Small today (5 editions); documented in the migration plan.
- [Supplier names hold CPF for individual suppliers] → Mask before storing, same function as act text; covered by a test.

## Migration Plan

1. `make migrate` applies `0002_awards` (two tables, two indexes). `make rollback` drops both tables; no other table changes.
2. Re-ingest stored editions with `force=1`.
3. No restart needed for the dashboard: the dashboards folder is mounted into the Grafana container and the file provider re-reads it every few seconds. Check the new panel shows 7 `parsed` and 0 `failed`.
4. Check: `SELECT count(*) FROM awards` equals the `supplier_blocks` logged by the ingest; `SELECT count(*) FROM awards WHERE NOT totals_match` is 0 for the current data.

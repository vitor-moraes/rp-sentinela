# Tasks

## 1. Schema

- [ ] 1.1 Create migration `0002` (`make migration name="add awards"`) with the `awards` and `award_items` tables and indexes from design.md in plain SQL, and a `downgrade()` that drops both; verify `make migrate`, `make rollback` and `make migrate` again all succeed and `\d awards` in `make psql` shows the columns
- [ ] 1.2 Add `awards` and `award_items` to the tables list in `docs/database.md` and verify the doc names every column used by the example queries in group 4

## 2. Parsing award data

- [ ] 2.1 Add an item row parser to `app/src/rag/ingestion/tables.py` (lot, item, quantity, optional brand, unit price, total as `Decimal`) and verify new tests in `app/tests/test_tables.py` cover the 6-cell row `1 | 1 | 25,0000 | METALCASTY | 419,0000 | 10.475,00` and the 5-cell row `4 | 4 | 10.600,0000 | 2,0600 | 21.836,00`
- [ ] 2.2 Make a block with a row outside the 5/6-cell shape cause the act to produce no award records, and verify with a test that the act's restructured text is unchanged from today
- [ ] 2.3 Add a tender header parser over the text before the tables (modality, tender number, process number, object across continuation lines, buyer after the last ", para ") and verify tests cover the one-line and two-line pregão/process cases from the cached editions and an object with no buying body
- [ ] 2.4 Add a closing-date parser (Portuguese month names, any case, searched over every line after the tables) and a price-registration rule on the object, and verify tests cover `Ribeirão Preto, 09 de Novembro de 2026.`, a closing that follows the failed-lots line, an act with no closing date, a "Registro de Preços" object and an "Aquisição de ..." object
- [ ] 2.5 Add a CNPJ normalizer to 14 digits and verify a test turns `CNP: 13.780.677/0001-31` into `13780677000131`
- [ ] 2.6 Add an `AwardRecord` builder that combines the header, blocks and items, masks the supplier name with `mask_cpf` and sets `totals_match`; verify tests cover a supplier name with a full CPF (`JOÃO DA SILVA 123.456.789-09` → `JOÃO DA SILVA [CPF]`) and a mismatched block that is kept and flagged
- [ ] 2.7 Change `restructure_awards` to also return the parsed tables so the pipeline does not parse twice, and verify all existing tests in `app/tests/test_tables.py` and `app/tests/test_chunking.py` still pass with `make test`
- [ ] 2.8 Build the golden set: copy the act text of four cached award acts into `app/tests/fixtures/awards/` with CPF prefixes replaced (covering two-line pregão/process with a remanescente award, one-line pregão, 5- and 6-cell rows, failed lots, CPF prefixes, price registration and direct purchase), write `golden.yaml` with the expected records and cross-check it against the printed text (item counts, totals and CNPJs), and verify a parametrized test compares every record and item field by field and names act, field and both values on failure

## 3. Storing awards at ingestion

- [ ] 3.1 Add `db.insert_awards(conn, edition_id, act_id, awards)` that inserts awards and their items, and verify a unit test with a fake connection checks the SQL parameters (CNPJ digits, `Decimal` totals, item `seq`)
- [ ] 3.2 Carry award records on `PreparedAct` and call `insert_awards` in `pipeline._store` right after each `insert_act`; verify with `make ingest since=2026-11-10 until=2026-11-10 force=1` that `SELECT count(*) FROM awards` equals the supplier blocks in the log line
- [ ] 3.3 Add `rag.awards`, `rag.award_items` and `rag.award_acts_failed` to the `prepare_acts` span, award/item counts to the per-edition log line, and a warning with title, page and reason for each failed award act; verify the attributes appear on the ingest trace in Grafana (`make grafana`)
- [ ] 3.4 Add the `rag.ingest.award_acts` (labels `rag.source`, `rag.outcome`) and `rag.ingest.awards` counters to `telemetry.py` and record them in the pipeline, counting only acts with an award table header; verify with a test in `app/tests/test_telemetry.py` using an in-memory metric reader that a parsed act, a failed act and a non-award act move the counters as the spec says
- [ ] 3.5 Add the "Award acts by outcome" panel to the Ingestion row of `infra/grafana/dashboards/overview.json` and describe it in `docs/observability.md`; verify after an ingest that the panel shows the parsed and failed counts
- [ ] 3.6 Update `docs/rag/ingestion.md` (what is extracted from award acts, the re-ingest note, and example queries: totals by CNPJ, awards by buyer, rows of one pregão; and a note that price-registration totals are maximums, not payments) and verify each example query runs in `make psql` against the re-ingested data

## 4. Backfill and integration check

- [ ] 4.1 Re-ingest the evaluation window with `make ingest since=2026-11-09 until=2026-11-13 force=1` and verify 7 award acts, 41 awards and 266 award items are stored, `SELECT count(*) FROM awards WHERE NOT totals_match` = 0, every award has an `act_date` on or before its edition's `published_on`, and the dashboard panel shows 7 parsed and 0 failed
- [ ] 4.2 Verify the golden acts' rows in the database equal `golden.yaml` (same extraction path as the unit test, now through ingestion and storage)
- [ ] 4.3 Verify the sum of `award_items.total` per award equals `awards.total` for every matching award, and that no `supplier_name` contains a CPF-shaped number
- [ ] 4.4 Run `make test` and `make eval` and verify tests pass and the RAG triad scores are unchanged (ingestion text and chunks did not change)
- [ ] 4.5 Update the README if needed (the "Tender tables go to a database" line in "How it works" now holds; add `docs/database.md` mention of awards to the docs table description) and verify the links resolve

## Workflow follow-up

- Propose one commit per task group following the README commit convention, and wait for approval before each commit.
- Archive the change with `/openspec-archive-change` after review, then start `add-gazette-mcp`.

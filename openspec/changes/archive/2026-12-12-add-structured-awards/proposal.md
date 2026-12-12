# Proposal

## Why

Questions like "how much did supplier X win in November?" or "who won pregão 0127/2026?" need exact numbers. Today the supplier, CNPJ and values from each EDITAL DE ADJUDICAÇÃO are only stored as text inside `acts.content`, so the answer model has to read and add up figures from text. The ingestion already parses these tables (`SupplierBlock` in `app/src/rag/ingestion/tables.py`) and then throws the parsed data away. Storing it is the first step towards the gazette MCP server's contract queries and the agents that will use it.

## What Changes

- New tables for tender awards: one row per supplier per award act (pregão number, process number, object, buying body, signing date, whether it is a price registration, supplier, CNPJ, declared total) and one row per awarded item (lot, item, quantity, brand, unit price, item total). Every row points to its act, so every figure can be cited.
- Ingestion stores the parsed award data in the same transaction as the edition, its acts and its chunks. Acts whose tables do not parse cleanly keep working as today and have no award rows.
- The supplier name goes through CPF masking before it is stored (individual suppliers can carry a CPF in their name). CNPJs are stored, normalized to 14 digits.
- Award blocks whose item totals do not add up to the declared "VALOR EMPRESA" are stored and flagged, not dropped.
- Most awards are *Registro de Preços*: the award fixes prices and maximum quantities, but the city hall may buy less or nothing. Each award is flagged so later answers can say "up to R$ X" instead of "paid R$ X".
- Observability: award counts on the ingestion spans and the per-edition log line, metrics for award acts parsed and failed and for awards stored, and a panel in the Ingestion section of the Grafana dashboard, so a new table layout that breaks the parser shows up as failures.
- A golden extraction set: hand-checked expected records for real award acts, compared field by field in a unit test.
- Existing data is filled by re-ingesting with `force=1`. Evaluation questions point to acts by date and title, not by id, so they are not affected by new act ids.
- Docs: `docs/database.md` (new tables), `docs/rag/ingestion.md` (what is extracted and example queries), README layout if needed.

**Out of scope**

- The MCP server and its contract query tool (next change: `add-gazette-mcp`).
- Contract extracts (EXTRATO DE CONTRATO, EXTRATO DA ATA DE REGISTRO DE PREÇO), amendments (termo aditivo) and homologações. They have a different layout and need their own parser.
- Failed lots ("lotes frustrados"), supplier addresses and the names of the officials who sign the act.
- Item descriptions: the award tables do not print them; only the act's object does.
- Any change to search, retrieval or answers.
- Evaluating answers to numeric questions ("how much did X win?"): nothing reads the awards yet. Those evals come with `add-gazette-mcp` (query results against the golden data) and `add-qa-agent` (numeric questions scored by exact match).
- Contract dates and terms (vigência): they are in contract extracts, not in award acts.

**Guardrails touched**

- *CPF masked, CNPJ kept*: applies to the new columns (supplier name masked; CNPJ stored).
- *Every claim has a source*: every award and item row keeps the id of the act it came from.

## Capabilities

### New Capabilities

- `gazette-awards`: extracting tender award data (suppliers, CNPJs, items, values and dates) from the Diário Oficial's award acts at ingestion, storing it as structured, citable records, and making extraction failures visible.

### Modified Capabilities

None. There are no specs yet; ingestion keeps its current behavior.

## Impact

- **Database**: new Alembic migration `0002` adding `awards` and `award_items`, both cascading from `acts` and `editions`.
- **Code**: `app/src/rag/ingestion/tables.py` (item cells, act header fields), `app/src/rag/ingestion/pipeline.py` (keep the parsed blocks, store them), `app/src/rag/db.py` (inserts).
- **Tests**: `app/tests/test_tables.py`, a new test for the award records, and a golden fixture in `app/tests/fixtures/`.
- **Telemetry**: two new counters in `app/src/rag/telemetry.py` and a new panel in `infra/grafana/dashboards/overview.json`.
- **Data**: a re-ingest of the stored editions (`make ingest since=... force=1`) regenerates embeddings, which costs OpenRouter calls.
- **No new dependencies.**

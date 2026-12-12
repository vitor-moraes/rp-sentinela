# Proposal

## Why

`add-structured-awards` treated the number printed before some supplier names (`60.265.452 RENAN VENANCIO DA CUNHA`) as the first digits of a CPF and stored those names as `[CPF] RENAN VENANCIO DA CUNHA`. That premise was wrong. The number is the root of the supplier's own CNPJ: a microempreendedor individual (MEI) is registered under a business name made of the CNPJ root followed by the owner's name. In the stored data, all 14 such prefixes use the CNPJ root layout (`XX.XXX.XXX`, not a CPF's `XXX.XXX.XXX-XX`), and in the 6 acts that also print the full CNPJ, it starts with the same digits (`60.265.452/0001-27`). The project keeps CNPJs because they are public company IDs, so masking them removes public data and labels it as a CPF, which is false.

## What Changes

- Supplier names keep the MEI CNPJ root as printed. `60.265.452 RENAN VENANCIO DA CUNHA` is stored unchanged.
- Real CPFs in supplier names are still masked with the same CPF masking as act text (`JOÃO DA SILVA 123.456.789-09` → `JOÃO DA SILVA [CPF]`).
- The award fixtures, the golden set and the tests go back to the names as printed.
- The 4 stored awards with masked MEI names (editions of 2026-11-10 and 2026-11-12) are fixed by re-ingesting those two editions.

**Out of scope**

- Act text and chunks: they were never changed by the prefix rule and already keep MEI names as printed. No change needed.
- The CPF masking rules in `pii.py`.
- The ingestion's commit behavior (it commits once at the end of a run, so interrupting it discards every edition of that run). Worth its own change.

**Guardrails touched**

- *CPF masked, CNPJ kept*: this change restores the "CNPJ kept" half for MEI names, and keeps CPF masking for real CPFs.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `gazette-awards`: the "No CPF in award records" requirement keeps the scenario for names with a leading number, now stating that MEI names keep their CNPJ root. The scenario title still says "CPF" because archiving refuses to drop a scenario from a MODIFIED block; a later change can rename it. This capability is introduced by `add-structured-awards`, which must be archived first.

## Impact

- **Code**: `app/src/rag/ingestion/awards.py` (remove the prefix rule).
- **Tests**: `app/tests/test_awards.py`, `app/tests/fixtures/awards/77125-31-*.txt` (file name and contents) and `golden.yaml`.
- **Data**: re-ingest 2026-11-10 and 2026-11-12 with `force=1` (regenerates their embeddings).
- **Docs**: `docs/rag/ingestion.md` says the supplier name has its "CPF removed"; make clear CNPJ roots in MEI names stay.

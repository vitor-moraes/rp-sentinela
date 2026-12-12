# Tasks

## 1. Keep MEI names as printed

- [ ] 1.1 Remove the CPF-prefix rule from `app/src/rag/ingestion/awards.py` so supplier names go only through `mask_cpf`, and fix the comments that call the prefix a CPF; verify with `make test` that the new tests in 1.2 pass
- [ ] 1.2 In `app/tests/test_awards.py`, replace the prefix-masking test with tests that `60.265.452 RENAN VENANCIO DA CUNHA` and `53857005 LEANDRO BOFFO LOBO` are kept as printed and that `JOÃO DA SILVA 123.456.789-09` is still masked; verify they pass with `make test`
- [ ] 1.3 Restore the printed names in the award fixtures: regenerate `77125-31-*.txt` from the cached PDF without replacing prefixes, rename it to drop `cpf-prefix` (e.g. `77125-31-locacao-0110-mei.txt`), update the 3 MEI names in `golden.yaml` and the test module docstring; verify the golden test passes and `grep -r "\[CPF\]" app/tests/fixtures/awards` finds nothing
- [ ] 1.4 Update `docs/rag/ingestion.md` so the award section says real CPFs are masked and MEI CNPJ roots are kept; verify the text matches the spec scenarios

## 2. Fix the stored data

- [ ] 2.1 Re-ingest the two affected editions with `make ingest since=2026-11-10 until=2026-11-10 force=1` and `make ingest since=2026-11-12 until=2026-11-12 force=1`, letting each run finish; verify in `make psql` that `select count(*) from awards where supplier_name like '%[CPF]%'` is 0, that the 4 MEI names start with their CNPJ root, and that the totals are still 41 awards and 266 items

## Workflow follow-up

- Archive `add-structured-awards` before archiving this change, since this change modifies the `gazette-awards` capability it introduces.
- Propose one commit for group 1 and wait for approval.

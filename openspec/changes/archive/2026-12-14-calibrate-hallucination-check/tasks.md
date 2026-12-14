# Tasks

## 1. What the executor sees

- [x] 1.1 Cut long list results between items, with the note "showing N of M <items>; call again with offset=K for the rest" (offset only when the tool takes one); other results cut at the limit as now; tests with a 52-act list, a result that fits, and a result without a list
- [x] 1.2 Collect citable ids only from the items shown; test that citing a cut act is an invalid citation
- [x] 1.3 The executor rule for partial lists; test that it reaches the executor

## 2. What the judge sees

- [x] 2.1 Keep, per run, the text the executor was shown for each result instead of the raw JSON; test
- [x] 2.2 The accuracy judge reads that text with the executor's per-result limit and a 60,000-character total; tests that an act after 8,000 characters reaches the judge and that a cut act does not

## 3. No-tools baseline

- [x] 3.1 No coverage lines to the executor when tools are off; test that neither input carries a `Coverage:` line

## 4. Docs

- [x] 4.1 `docs/agents/README.md` (cutting lists, partial lists, ids), `docs/agents/deliverables.md` (what the judge reads, no server data without tools)

## 5. Measure on real data

- [x] 5.1 `make test` passes
- [x] 5.2 `make deliverables` three times and `make eval-agents` once; the hallucination rule holds in all three runs; record the numbers in `docs/agents/deliverables.md`

# Tasks

## 1. Coverage

- [x] 1.1 Gazette and news servers add a `Coverage:` line to their instructions, read from the database at start (and a "no data" form); tests
- [x] 1.2 The gateway keeps the `Coverage:` line from `client.instructions` when it opens a session, checks its shape, and the catalog exposes `coverage` per server; tests with fake servers (with, without, and a malformed line)

## 2. Planner and executor

- [x] 2.1 The planner lists the coverage lines under the tools and gets the date rules for news; tests that the lines and rules reach it
- [x] 2.2 The executor gets the coverage lines and the rules for empty results and counts; tests that they reach it

## 3. Judges

- [x] 3.1 Call judge with `correct`, `unnecessary`, `incorrect`, explanation first, and the two rubric sentences; `unnecessary` becomes a `suboptimal` step; `tool_accuracy_judge` in `make eval-agents` unchanged in meaning; tests
- [x] 3.2 Keep `call_judgements` (label and explanation) in both reports; test
- [x] 3.3 The accuracy rubric sentence on empty results; test that the prompt carries it

## 4. Docs

- [x] 4.1 `docs/agents/README.md` (coverage, date rules, empty results, counts), `docs/agents/deliverables.md` (three labels, explanations), `docs/mcp/` pages for the coverage line

## 5. Measure on real data

- [x] 5.1 `make test` passes
- [x] 5.2 `make deliverables` and `make eval-agents`; compare with the previous run: completion rate, tool call accuracy, the health hallucination warning, procurement tokens; record the numbers in `docs/agents/deliverables.md`
- [x] 5.3 Not needed: the health plan now uses a news window inside the coverage, so the `validate_plan` check was not added. Procurement regression and health warning recorded in `docs/agents/deliverables.md`

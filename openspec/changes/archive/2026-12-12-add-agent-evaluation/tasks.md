## 1. Test set

- [x] 1.1 Write `app/evals/agents.yaml` with 5 cross-server questions, each checked against the database: servers, reference trajectory, minimum calls, allowed tools, required acts and articles, facts and a reference answer
- [x] 1.2 Loader: validation (two servers or more, complete reference), required acts found by edition, page and text and articles by URL, failing when one does not match exactly one row; tests

## 2. Metrics

- [x] 2.1 Completion checks (facts without accents, case or spacing; citations; servers reached; no invalid citations); tests
- [x] 2.2 Efficiency (calls, reference efficiency, repeated calls, calls over the reference) and the convergence score per question; tests, including the zero-call case
- [x] 2.3 Tool call code checks (selection, parameters with CNPJ and date normalisation, valid); tests, including a wrong topic key
- [x] 2.4 Trajectory matches (in order, any order, subset); tests

## 3. Judges

- [x] 3.1 Completion, tool call and trajectory judge prompts with rubrics, `<material>` delimiters and JSON answers; parsing with judge errors; tests with a fake judge, including an answer that tries to instruct the judge

## 4. Runner and reports

- [x] 4.1 `python -m sentinela.evaluation.agents [--runs] [--only]` and `make eval-agents [runs=3] [only=<id>]`: runs, error runs, per-question and overall summaries
- [x] 4.2 The JSON report with the configuration and every run, and the printed comparison with the previous agents report; tests
- [x] 4.3 Tracing: `sentinela.eval.agent_run` with the agent's trace and the judges inside and the scores as attributes; a telemetry test

## 5. Docs

- [x] 5.1 `docs/agents/evaluation.md` (the method and how it maps to the course, the test set, each metric, the judges, reports as experiments, how to read the results, limits); README docs table; `docs/commands.md`; `docs/observability.md`

## 6. Run it

- [x] 6.1 `make test` passes
- [x] 6.2 `make eval-agents` on the real data (5 questions × 3 runs): report saved, cost recorded
- [x] 6.3 Record the results in `docs/agents/evaluation.md`: the summary table and two step-by-step trajectory evaluations, with what they show

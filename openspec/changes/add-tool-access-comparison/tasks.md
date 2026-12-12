# Tasks

## 1. No-tools mode and tokens

- [ ] 1.1 `Agent(..., tools=False)`: empty catalog and the no-tools line for the planner, empty plans accepted, executor not bound to tools, tool calls in its reply not run; tests that the gateway receives no call
- [ ] 1.2 `telemetry.usage_scope()` summing input and output tokens and counting calls without usage; `Answer.prompt_tokens`, `completion_tokens`, `usage_complete`; tests that judge calls outside the scope are not counted

## 2. Test set

- [ ] 2.1 Rewrite `education-procurement-awards` to need topics and the gazette; read the topic count for the window from the database for its reference answer and `must_state`; update its reference trajectory and allowed tools
- [ ] 2.2 A test that the 5 questions each list at least 2 servers and together list gazette, news and topics

## 3. Judging and scores

- [ ] 3.1 `judge_accuracy` with the rubric, reason before score, and the hallucination list; tests with a fake judge
- [ ] 3.2 Steps from a run and their verdicts (plan, tool_call, final_answer); tests for repeated, refused, outside-the-allowed and planned-too-much cases
- [ ] 3.3 The three 1–5 scores from the verdicts and the completion check; tests for each formula and the coherence rules
- [ ] 3.4 The trajectory rationale judge (cites steps, justifies each score, proposes an improvement); test with a fake judge

## 4. Deliverables

- [ ] 4.1 `make deliverables`: each query once with tools and once without, each run traced as `sentinela.eval.comparison_run`, writing `deliverables/mcp_comparison_results.json` and `deliverables/evaluation_results.json`; an error when fewer than 2 trajectories qualify
- [ ] 4.2 `make deliverables-check`: every rule of the brief for the three files, with failures and warnings; tests with valid and broken files
- [ ] 4.3 `deliverables/enterprise_hardening.md`: one paragraph, 150–250 words, covering governance, policy enforcement, fine-grained authorization and audit trails for this platform

## 5. Docs

- [ ] 5.1 `docs/agents/deliverables.md`: what each file holds, how scores and verdicts are computed, how to regenerate and check them
- [ ] 5.2 README (docs table, commands), `docs/commands.md`

## 6. Run on real data

- [ ] 6.1 `make test` passes
- [ ] 6.2 `make deliverables` writes both files; `make deliverables-check` passes, and any query where tools did not help is reported

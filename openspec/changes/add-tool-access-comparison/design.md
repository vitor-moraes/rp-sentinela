# Design

## Context

- `make eval-agents` (`sentinela/evaluation/agents.py`) already runs the 5 cross-server questions 3 times and scores completion (judge plus code checks), efficiency, tool call accuracy (code plus judge) and the trajectory, on 0–1 scales, into `app/evals/reports/`.
- The agent graph always plans with the read-only catalog and binds the planned tools to the executor. There is no way to run it without tools.
- `telemetry.record_model_call` receives each call's input and output tokens and adds its cost to the open root span (`RootTrace.cost_usd`). Tokens are recorded on spans and in a histogram, but not summed per run.
- In the evaluation, the judge calls run inside the same root span as the agent, so a per-trace sum would mix agent and judge tokens.
- `education-procurement-awards` lists `topics` among its servers, but the agent answers it from `gazette.query_awards` alone; no other question needs topics.

## Goals / Non-Goals

**Goals:** the two JSON files and the paragraph, exactly as the brief specifies; scores that are reproducible from the run and coherent with step verdicts; a check that fails loudly on any rule the files break.

**Non-goals:** improving the agents' scores; the other brief's ReAct and benchmark; several runs per query in the deliverables.

## Decisions

### 1. No-tools mode is a flag on the agent, not a separate agent

`Agent(..., tools=False)` keeps the same planner and executor and the same graph, so the comparison isolates tool access:
- the planner gets an empty tool list and the line "No tools are available in this run: plan no steps, and say in the notes that the answer must come from general knowledge";
- `validate_plan` accepts an empty plan when tools are off;
- the executor is not bound to any tool; if its reply still contains a tool call, the call is not run and the turn goes to the check with the text it gave.

*Alternative considered:* a plain single-model call for the no-tools run. Rejected: the brief compares the same agents with and without tool access, and asks for planner and executor tokens in both.

### 2. A token accumulator scoped to one run

`telemetry.usage_scope()` is a context manager backed by a `ContextVar`. While it is open, `record_model_call` adds each call's input and output tokens to it, and counts calls that report no usage. The comparison opens it around `agent.run` only, so judge calls (made after the scope closes) are not counted. The result is stored on the `Answer` as `prompt_tokens`, `completion_tokens` and `usage_complete`.

### 3. One accuracy judge, used for both modes

`judge_accuracy(question, ground_truth, answer, tool_results | None)` returns `reason`, `accuracy_score` (1–5) and `hallucinations` (a list of short strings). The rubric:
- 5 fully matches the ground truth; 4 minor omissions; 3 partly correct; 2 mostly wrong or mostly missing; 1 wrong or no relevant content;
- a hallucination is a specific fact, entity, number, date or tool output that is in neither the ground truth nor the tool results; general statements and "I could not access this" are not hallucinations.

The reason comes before the score in the schema, as in the digest judge, so the model writes its reasoning first.

### 4. Step verdicts drive the scores

Steps are built from the agent's trajectory (`plan`, `call` and the final answer). Verdicts are computed in code from facts we already have (gateway status, repeated calls, allowed tools, the reference's minimum calls, the completion check) plus the existing call judge for `incorrect`. The three scores then follow fixed formulas (see the spec), so the coherence rules of the brief hold by construction:
- efficiency 5 is only possible with no suboptimal step;
- tool call accuracy 5 is only possible with no incorrect call.

The rationale of each trajectory evaluation is written by a judge that receives the steps with their verdicts and the scores, and is asked to cite step numbers, justify each score and propose at least one improvement. The scores themselves are not the judge's to change.

### 5. One run per query, both files from the same runs

`make deliverables` runs each query once with tools and once without (10 agent runs), then writes both files from those runs, so `tool_calls` and the trajectory match across files. `make eval-agents` stays the place to measure stability over several runs.

If a tool-enabled run uses fewer than 2 servers, or the runs together miss a server, the file is still written and the check reports it, so the result is visible rather than hidden by a retry.

### 6. The procurement question needs topics

It becomes: "Quantos atos de Compras e Contratos (procurement-contracts) saíram entre 09/11/2026 e 13/11/2026, e quais adjudicações da Secretaria de Educação saíram em 10/11/2026, com que valor total?". The count comes from `topics.list_topics` for that window; the awards from `gazette.query_awards`. The ground truth count is read from the database when the question is written, and stated in the reference answer and `must_state`.

### 7. The check is separate from the generator

`python -m sentinela.evaluation.deliverables check` (`make deliverables-check`) reads the three files and validates every rule of the brief, without calling a model. It can be run on files edited by hand.

### 8. Where things live

- `sentinela/evaluation/comparison.py`: running a query in both modes, the accuracy judge, steps, verdicts and scores.
- `sentinela/evaluation/deliverables.py`: writing and checking the files, and the command line.
- `deliverables/` at the repository root, committed.

## Risks / Trade-offs

- **Topic labels are not reviewed.** The procurement count depends on them. → The ground truth is the database's current count, which is what the tools return; the doc states this.
- **Judge variance.** One run per query and one judge call per answer. → Scores are reported as measured; `make eval-agents` remains for stability, and the check warns when a tool-enabled run scores below its no-tools run.
- **The brief's expectation may fail.** A tool-enabled run could score lower than its no-tools run. → The check warns per query, and the result is reported, not hidden.
- **Provider usage missing.** → Counted as zero, and `usage_complete=false` is recorded on the run.

## Migration Plan

No schema change. Rewrite one question in `app/evals/agents.yaml`, run `make deliverables` (about US$ 0.05), then `make deliverables-check`, and commit `deliverables/`.

## Open Questions

None.

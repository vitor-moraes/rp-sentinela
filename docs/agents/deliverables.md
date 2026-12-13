# Tool-access comparison and deliverables

`make deliverables` runs each of the 5 cross-server questions twice: once with the agents' tools, and once without. It judges every run and writes three files to `deliverables/` at the repository root. `make deliverables-check` validates all three against the brief's rules without calling a model.

## The runs

- **With tools:** the planner plans, the executor calls the planned tools, and the answer cites what the tools returned.
- **Without tools** (`Agent(..., tools=False)`): the planner is told no tools are available and plans no steps; the executor is offered no tools; the gateway is never called. `mcp_servers_used` is `[]` and `tool_calls` is `0` by construction.

Each run is one trace, `sentinela.eval.comparison_run`, with `eval.query_id`, `eval.tools_enabled` and the scores as attributes.

## Tokens

`prompt_tokens`, `completion_tokens` and `total_tokens` are summed from the provider's usage reports over the planner and executor calls of the run only. Judge calls are not counted. If a provider returns no usage for a call, that call adds zero and the run records `usage_complete: false`.

## Accuracy and hallucinations

An accuracy judge compares the answer with the question's ground truth (`app/evals/agents.yaml`) and returns:

- `accuracy_score`, from 1 (mostly incorrect) to 5 (fully correct);
- `hallucinations`, the list of specific facts, entities, numbers, dates or tool outputs that are in neither the ground truth nor the tool results. Its length is `hallucination_count`.

The judge sees the tool results in full (up to 40,000 characters), so a figure taken from a result is not a hallucination. Saying that information is not available is not a hallucination.

## Steps and verdicts

A tool-enabled run becomes ordered steps:

- `plan` (planner): `correct`; `suboptimal` when it plans more than the reference's minimum calls plus one; `incorrect` when it was refused.
- `tool_call` (executor): `incorrect` when the gateway refused it (`refused`, `invalid`), it failed (`error`), or the call judge says `incorrect`; `suboptimal` when it repeats an earlier call with the same tool and arguments, when it uses a tool outside the question's allowed list, or when the call judge says `unnecessary`; otherwise `correct`. A server outage (`unavailable`) is not counted as a wrong call. The judge's label and explanation for each call are kept next to the steps (`call_judgements`).
- `final_answer` (executor): `correct` when the completion check passes; `incorrect` when the judge says incomplete; otherwise `suboptimal`.

## Scores (1 to 5)

The scores are fixed functions of the verdicts and of the completion check, so they cannot contradict each other:

- `task_completion_score`: 5 complete with every code check passing; 4 complete with a code check failing; 3 partial; 1 incomplete.
- `step_efficiency_score`: 5 minus the number of `suboptimal` steps, at least 1. A 5 needs no suboptimal step.
- `tool_call_accuracy_score`: 5 when no call is `incorrect`; otherwise 1 plus 3 times the share of correct calls, rounded. A 5 needs no incorrect call.

## The files

**`mcp_comparison_results.json`:** one record per question, with `with_mcp` and `without_mcp`. Each holds `mcp_servers_used` (the distinct servers of calls that reached a server), `tool_calls` and `metrics` (`accuracy_score`, `hallucination_count`, `prompt_tokens`, `completion_tokens`, `total_tokens`).

**`evaluation_results.json`:**
- `query_evaluations`: one entry per question, from the tool-enabled run, with the three scores, `steps_taken`, `tool_calls` (equal to `with_mcp.tool_calls`) and a rationale built from the completion judgement.
- `trajectory_evaluations`: every run with at least 3 steps, both agents, and tool calls on at least 2 servers. Each lists every step with its verdict, the three scores, and a rationale that cites steps, justifies each score and proposes an improvement. The generator refuses to write the file if fewer than 2 runs qualify.
- `aggregate`: `task_completion_rate` (share of questions with a completion score of at least 4) and the mean of each score.

**`enterprise_hardening.md`:** one paragraph of 150 to 250 words on governance, policy enforcement, fine-grained authorization and audit trails. It is written by hand and checked for length, paragraph count and the four areas.

## Checking

`make deliverables-check` fails when any rule of the brief is broken:
- schemas and scales (1 to 5 scores, integer tokens, `total_tokens` equal to the sum);
- at least 2 servers per tool-enabled run; `without_mcp` with `[]` and `0`; all three servers across the file;
- one `query_evaluations` entry per question, with `tool_calls` equal across the two files;
- at least 2 trajectories, each with both agents, at least 3 steps and at least 2 servers, its `tool_call` steps matching the query's `tool_calls`;
- score and verdict coherence;
- the aggregate values;
- the hardening paragraph.

It also warns, without failing, when a tool-enabled run is less accurate or hallucinates more than its run without tools. The brief expects the opposite; the warning shows where it does not hold.

## Regenerating

```bash
make deliverables          # about US$ 0.05: 10 agent runs and their judges
make deliverables-check    # no model calls
```

Each generation also saves the full runs, with every step, answer and judge reason, to `app/evals/reports/<timestamp>-deliverables.json`.

## Limits

- One run per question. Stability over several runs is measured by `make eval-agents`.
- The judges are models from the same family as the agents, so they can share blind spots. The step verdicts for calls and completion are checked in code wherever a rule can be stated in code.
- The procurement question's counts come from the topic labels, which are not yet reviewed (see the topic classification change).

## Measured after the planning change

Measured on the same five questions, with real runs (`make deliverables` and `make eval-agents`), against the numbers before the change.

| Measure | Before | After |
|---------|--------|-------|
| Task completion rate (deliverables, tools on) | 0.40 | 0.60 |
| Mean tool call accuracy (deliverables, tools on) | 3.2 | 4.4 |
| `make eval-agents` convergence | 0.46 | 0.83 |
| `make eval-agents` step efficiency | 0.78 | 0.83 |
| `make eval-agents` trajectory score | 0.58 | 0.56 |
| Hallucinations, health question (tools on) | 2 | 4 |
| Accuracy, procurement question (tools on) | 5 | 2 |
| Tokens, procurement question (tools on) | 62,168 | 9,088 |

What the numbers say:

- **The news window is fixed.** The health plan now searches news from 2026-12-10 to 2026-12-12, inside the coverage. The planner's rule was enough, so the `validate_plan` check for news windows outside the coverage was not needed.
- **Health still warns.** The judge counts details that the answer took from a long tool output as hallucinations, because it reads each result only up to 8,000 characters. The executor also used the topic key `saude` twice before it used `health`. Both are open.
- **Procurement regressed.** Without paging, the run calls `query_awards` with `buyer="Secretaria de Educação"`. The register says "Secretaria Municipal de Educação", the filter matches nothing, and the answer honestly reports no award. Before the change, paging through the acts found the award. The fix is a partial buyer match in `query_awards`, which is a separate change.


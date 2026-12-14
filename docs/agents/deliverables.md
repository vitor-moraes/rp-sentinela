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
- `claims`, the specific facts, entities, numbers, dates or tool outputs of the answer, each with a `fabricated` flag. The flag is true only when the claim is in neither the ground truth nor the tool results. `hallucination_count` is the number of claims flagged `fabricated`.

The judge (on `AGENT_JUDGE_MODEL`, Sonnet 5.5 by default) reads each tool result as the executor was shown it (up to 13,000 characters each, 60,000 in total), so a figure taken from a result is not a hallucination. Saying that information is not available is not a hallucination.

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
make deliverables          # 10 agent runs and their judges; each report records the cost
make deliverables-check    # no model calls
```

Each generation also saves the full runs, with every step, answer and judge reason, to `app/evals/reports/<timestamp>-deliverables.json`.

## Limits

- One run per question. Stability over several runs is measured by `make eval-agents`.
- The judges (Sonnet 5.5) are Claude models, like the agents (Haiku 5.5), so they can share blind spots. The step verdicts for calls and completion are checked in code wherever a rule can be stated in code.
- Cost: the agents cost a few cents per generation. The Sonnet judges' cost is not in the reports.
- The procurement question's counts come from the topic labels, which are not yet reviewed (see the topic classification change).

## Measured with Haiku agents and the Sonnet judge

Three runs of `make deliverables` in a row, with the planner and executor on Haiku 5.5 and the judges on Sonnet 5.5. Reports `20261214-074706`, `20261214-075118` and `20261214-075523` in `app/evals/reports/`.

| Measure | Run 1 | Run 2 | Run 3 |
|---------|-------|-------|-------|
| Hallucinations, tools on (all 5 questions) | 0 | 0 | 0 |
| Hallucinations, tools off | 0 | 0 | 0 |
| Mean accuracy, tools on | 5.0 | 5.0 | 5.0 |
| Mean accuracy, tools off | 1.0 | 1.2 | 1.2 |
| Mean step efficiency, tools on | 5.0 | 4.8 | 5.0 |
| Mean tool call accuracy, tools on | 5.0 | 5.0 | 5.0 |
| Task completion rate, tools on | 1.0 | 1.0 | 1.0 |
| Total tokens, tools on (5 questions) | 87,062 | 86,655 | 87,750 |

Two fixes came after these runs. A later generation (`20261214-091049`) had five hallucinations on the health question: the executor counted the acts per edition itself and got 56 where the tool said 52. The executor now gives only the counts the results state. The call judge also marked as `incorrect` a news search over the period the question asked for, outside the news coverage, which is the step the planner's rule asks for; it now accepts it. Three runs in a row after both fixes, `20261214-091548`, `20261214-092005` and `20261214-092819`, passed with no hallucination, accuracy 5 on every question or all but one at 4, tool call accuracy 5.0 and step efficiency 5.0. The files in `deliverables/` are from `20261214-092819`.

What changed since the previous configuration (Sonnet agents, Haiku judge: completion rate 0.2 to 0.6, tool call accuracy 4.2 to 5.0):

- **The agents' prompts.** The executor answers only what is asked; the planner fills the arguments the question gives and plans no confirmation steps. See [the agents](README.md#plans-and-answers).
- **The judges' inputs.** The completion, trajectory and call judges now read the whole answer, the tool results as the executor saw them, the coverage lines and the earlier calls. A correct extra fact no longer makes an answer `partial`.
- **The models.** Haiku agents with these prompts score as well as Sonnet agents did, at about a twentieth of the cost (US$ 0.04 against US$ 0.81 for `make eval-agents`). The judges moved to Sonnet, which was steadier than Haiku.
- **The numbers before these changes are not comparable**: the judges read less, and the hallucination judge before the claim judge counted supported items.

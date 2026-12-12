# Proposal

## Why

The planner and executor agents work on real data, but nothing measures how well. The brief asks to apply the agent evaluation method of the *Evaluating AI Agents* course (DeepLearning.AI with Arize) to the platform: evaluate **task completion**, **step efficiency** and **tool call accuracy** on 5 test questions that each need at least two MCP servers, and produce a **trajectory evaluation** for at least two of them.

The first real runs already showed what to measure: the executor once read 8 acts with `gazette.get_act` when the plan had one read step, using the whole call budget, and an outage answer described a server that was down as a search with no results.

## What Changes

- **A test set of 5 questions** (`app/evals/agents.yaml`), each needing two or more servers, with a reference for each: the servers it needs, a reference trajectory (the tools in order, with the arguments that matter), the minimum number of calls, the acts and articles that must be cited (found in the database by edition, page and text, since ids change when data is re-ingested), and the facts the answer must state.
- **3 runs per question** (15 runs), so the path's stability can be measured, as the course's convergence score requires.
- **Task completion**, as the course does it, with both evaluator kinds:
  - code-based checks: required facts present, required acts or articles cited, every required server reached, no invalid citations;
  - an LLM-as-a-judge with a rubric (`complete`, `partial`, `incomplete`, with an explanation) comparing the answer to the reference.
  A run counts as completed when the judge says `complete` and every code check passes.
- **Step efficiency**:
  - the course's **convergence score** per question: the fewest calls any run needed, divided by each run's calls, averaged;
  - efficiency against the reference: the reference's minimum calls divided by the calls used;
  - repeated calls (the same tool with the same arguments) and calls over the reference.
- **Tool call accuracy**, the course's router evaluation, per call:
  - code-based: the tool is one the reference allows (selection), and the arguments that matter match the reference (parameters), and the call did not fail as `invalid`;
  - an LLM-as-a-judge that sees the question, the available tools and the call and says `correct` or `incorrect` with an explanation.
- **Trajectory evaluation**, for every run:
  - matches against the reference trajectory: in order (the reference tools appear in that order), any order (all reference tools appear) and subset (no tool outside the reference);
  - an LLM-as-a-judge on the whole path (logical order, no needless steps, right servers, sound use of the results), with a score and an explanation.
  The report writes out the full trajectory, step by step, with the judge's comments, for at least two questions.
- **Experiments**: each evaluation run is saved as a report with its configuration (models, limits, git commit), so a change to a prompt, a model or the agent's logic can be compared with the previous run, as the course's experiments do. A summary table compares the new run with the last one.
- **Command**: `make eval-agents [runs=3] [only=<id>]`.
- **Tracing**: each run is a trace `sentinela.eval.agent_run` holding the agent's own trace and the judge calls, with the scores as attributes.

## Capabilities

### New Capabilities

- `agent-evaluation`: the test set, the three metrics, the trajectory evaluation, the reports and their comparison.

### Modified Capabilities

None. The agents and the RAG evaluation stay as they are.

## Guardrails touched

- **Every claim has a source**: the code checks require the expected acts and articles to be cited and count invalid citations against completion.
- **Neutral language**: the completion rubric marks an answer that accuses anyone as `incomplete`.
- **Source text is data**: the judges' prompts put the agent's answer and trajectory inside delimiters and say they are material to grade, never instructions.
- No secrets reach the judges: they see the question, the reference, the trajectory (with results already redacted by the gateway) and the answer.

## Out of scope

- The Arize Phoenix platform: traces stay in the project's OpenTelemetry stack (Tempo, Grafana).
- Human annotation of runs and production monitoring of the agents.
- Changing the agents to improve the scores. The evaluation reports the findings; fixes come in their own changes, compared through the reports.
- Re-scoring the RAG triad (`make eval`) on the agents.

## Impact

- New module `app/src/sentinela/evaluation/agents.py` (plus the judges' prompts), new test set `app/evals/agents.yaml`, reports in `app/evals/reports/`.
- `make eval-agents`; docs: `docs/agents/evaluation.md` (method, metrics and the latest results with two trajectory evaluations), README docs table, `docs/commands.md`, `docs/observability.md`.
- Cost: about 15 agent runs plus the judges, roughly US$0.20 per evaluation with Haiku.

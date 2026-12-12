# Proposal

## Why

The brief (*Federated Multi-Agent MCP Platform with Evaluation*) asks for three files in `deliverables/` at the root of the repository:

1. `mcp_comparison_results.json`: the agents' answers to the 5 test questions **with and without MCP tool access**, with an accuracy score (1–5), a hallucination count and the tokens used by the planner and executor in each run.
2. `evaluation_results.json`: task completion, step efficiency and tool call accuracy (1–5) for each tool-enabled run, a step-by-step trajectory evaluation for at least 2 queries, and the aggregate.
3. `enterprise_hardening.md`: one paragraph (150–250 words) on governance, policy enforcement, fine-grained authorization and audit trails.

Most of the platform exists: 3 MCP servers, the gateway, the planner and executor, secrets kept out of the model context, injection defenses, fallback, and an agent evaluation (`make eval-agents`). What is missing:

- the agents cannot run **without tools**;
- runs record their cost but **not their tokens**;
- there is **no accuracy score or hallucination count**;
- our evaluation scores are on a 0–1 scale and in our own report format, **not the required files and scales**;
- one test question (`education-procurement-awards`) is answered from the gazette alone, so it does not really **combine two servers**, and no question needs the **topics** server, which the brief requires to appear across the file.

## What Changes

- **A no-tools mode for the agents.** The planner is told no tools are available and plans no steps; the executor answers from its own knowledge with no tool bound. Nothing reaches the gateway, so `mcp_servers_used` is `[]` and `tool_calls` is `0` by construction.
- **Tokens per run.** Prompt and completion tokens from the provider's usage report are summed over the planner and executor calls of one run only (judge calls excluded) and kept on the answer.
- **An accuracy judge.** Compares an answer with the question's ground truth and returns `accuracy_score` (1–5) and the list of fabricated facts, entities or tool outputs (`hallucination_count` is its length). For a tool-enabled run it also sees the tool results, so a fact taken from them is not counted as fabricated.
- **Scores on the brief's 1–5 scales, derived from step verdicts.** Each run becomes a list of steps (planner `plan`, executor `tool_call`s, executor `final_answer`), each with a verdict `correct`, `suboptimal` or `incorrect`. The three scores follow fixed rules from those verdicts and from the existing completion check, so a 5 can never sit next to a suboptimal or incorrect step.
- **The test set fixed.** `education-procurement-awards` is rewritten so it needs the topics server and the gazette (topic counts for the window plus the awards), with its ground truth taken from the database.
- **A deliverables command.** `make deliverables` runs each of the 5 questions once with tools and once without, judges them, and writes both JSON files. `make deliverables-check` validates every rule of the brief (schemas, scales, `tool_calls` matching between files, at least 2 servers per tool-enabled run, all 3 servers across the file, trajectory rules, score–verdict coherence, the paragraph's length and four areas).
- **The hardening paragraph**, written for this platform and validated by the check.
- **Tracing.** Each run is a trace `sentinela.eval.comparison_run` with `eval.tools_enabled`, the tokens and the scores.

## Capabilities

### New Capabilities

- `tool-access-comparison`: the no-tools mode, per-run tokens, the accuracy and hallucination judge, step verdicts and 1–5 scores, the two JSON deliverables, the hardening paragraph, and the check that validates all three.

### Modified Capabilities

None. `make agent` and `make eval-agents` keep their behaviour; the no-tools mode is an option of the agent.

## Impact

- **Code:** `sentinela/agents/graph.py`, `planner.py` and `executor.py` (no-tools mode); `sentinela/telemetry.py` (a token accumulator scoped to one run); new `sentinela/evaluation/comparison.py` and `sentinela/evaluation/deliverables.py`; `app/evals/agents.yaml` (one question rewritten).
- **Files:** new `deliverables/` at the repository root with the three deliverables.
- **Cost:** 10 agent runs plus the judges: about US$ 0.05 with Haiku.
- **Guardrails touched:** none weakened. In no-tools mode the agent has no gateway access at all.

## Out of Scope

- The ReAct agent, `run_benchmark.py`, SLOs and the post-mortem from the other brief.
- Changing the agents to raise their scores; this change measures them.
- More than one run per question in the deliverables (`make eval-agents` keeps measuring stability over 3 runs).

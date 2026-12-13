# Design

## Context

- Last deliverables run (`app/evals/reports/20261212-202221-deliverables.json`):
  - **health:** `news.search_news` was called with `since 2026-11-09, until 2026-11-13`, the acts' window. News covers 2026-12-10 to 2026-12-12, so the result was empty, and the answer said there was no health news.
  - **procurement:** after `topics.list_topics` gave 97 acts, the executor called `gazette.list_acts` with offsets 50, 100, 150 and 200.
  - **awards, water and education:** `gazette.get_act` on an id returned by an earlier step was judged `incorrect`.
- The servers already send MCP instructions (`MCPServer(name, instructions=...)`), and the MCP client exposes them (`Client.instructions`), but the gateway does not read them.
- The planner input is today's date, the question and one line per tool (name, arguments, first line of the description).
- The call judge returns `correct` or `incorrect` with an explanation; only the label is kept in the report.

## Goals / Non-Goals

**Goals:** the planner picks windows the data covers; empty results are reported with their period; no recounting; call verdicts that separate wasteful from wrong; judge explanations available for review.

**Non-goals:** new tools, changes to the test set, a different model.

## Decisions

### 1. Coverage travels in the MCP instructions

Each data server computes its coverage when it starts (`min` and `max` of `editions.published_on` and of `news_articles.published_at`) and appends a `Coverage:` line to its instructions. The gateway reads `client.instructions` when it opens the session and keeps only the `Coverage:` line, which the catalog exposes as `catalog.coverage[server]`.

*Alternatives considered:*
- A coverage tool on each server. Rejected: one more call per question, counted in the trajectory and the efficiency score.
- Putting the coverage in a tool description. Rejected: it belongs to the server, not to one tool, and descriptions are written to be about arguments.
- The runner querying the database. Rejected: the agents reach data only through the gateway.

Only the `Coverage:` line passes, never the rest of the instructions, so a server cannot use its instructions to steer the planner. The line is also checked against a fixed shape (`Coverage: ... from YYYY-MM-DD to YYYY-MM-DD.` or the "no data" form) and dropped if it does not match.

### 2. Planner and executor rules

Planner, new rules:
- "Data coverage" lines are listed under the tools.
- Use a date window for news only when the question gives one for the news. For recent news without a window, use the latest days in the news coverage, or no window.
- Never reuse a window the question gives for the acts in a news step, unless the question asks for news in that same window.

Executor, new rules:
- When a search or list returns nothing, say the period searched and, if the coverage is known, the period the source covers. Do not say the information does not exist.
- When a result already gives a count or a total, use it, and do not page through a list to count again.

The executor gets the coverage lines too, in its first message, so it can state the source's period.

### 3. Three call labels

The call judge's schema becomes `label: correct | unnecessary | incorrect`, with the explanation first. Step verdicts:
- `incorrect` → `incorrect`;
- `unnecessary` → `suboptimal`;
- `correct` → the code rules (repeated or outside the allowed list → `suboptimal`).

The tool call accuracy score counts only `incorrect` against a call, so wasteful calls lower efficiency, not accuracy. In `make eval-agents`, `tool_accuracy_judge` counts `unnecessary` as not correct, as before, so its history stays comparable.

The rubric adds two sentences: reading an act or article found in an earlier step, to quote or cite it, is correct; paging or repeating a call for something an earlier result already gave is unnecessary.

### 4. Explanations kept

`score_run` keeps `call_judgements: [{label, explanation}]` next to `call_verdicts`. The comparison report and the agent evaluation report both carry them.

### 5. Empty results in the accuracy rubric

One sentence is added: "A statement that a search or list returned nothing for a stated period is not a hallucination when the tool result for that call was empty." The judge sees the tool results, but an empty result is often `[]` or `{"items": []}`. The rule makes clear that this counts as evidence.

## Risks / Trade-offs

- **The planner may still pick the acts' window.** → The rule is measured on the health question. If it is not enough, the next step is a check in `validate_plan` that refuses a news window entirely outside the news coverage, with that reason, so the planner is asked again.
- **A third label shifts scores.** → Accuracy can only rise (wasteful calls stop counting as wrong), and efficiency can fall. Both are reported against the previous run.
- **Coverage is stale if data is ingested while a server runs.** → Servers are started per gateway session, so a new session reads the new range.
- **Judge variance.** One run per question. → Compare with `make eval-agents` over 3 runs as well.

## Migration Plan

No schema change. After the code:
1. Run `make deliverables` and `make eval-agents`, and compare with the previous reports.
2. Regenerate and commit the deliverables.

Rollback: revert the change; the reports keep the previous numbers.

## Open Questions

None.

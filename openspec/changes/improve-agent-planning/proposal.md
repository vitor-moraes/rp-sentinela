# Proposal

## Why

The last deliverables run showed three problems in the agents and one in the judges:

1. **The wrong date window for news.** Asked for health acts between 09/11 and 13/11 *and recent news*, the planner reused the acts' window for the news search. News only covers 10/12 to 12/12, so the search came back empty. The planner knows today's date, but not which period each server covers, and has no rule for "recent".
2. **An empty search reported without its period.** The executor wrote that the news search "returned no articles" without saying for which period. The statement was true for the window searched, but a reader takes it as "there is no health news". It should say the period searched and, when known, the period the source covers.
3. **Recounting what a tool already counted.** In the procurement question, `topics.list_topics` gave the count of acts, and the executor still paged `gazette.list_acts` four times (offset 50 to 200): 5 extra calls and about 60,000 tokens.
4. **The call judge marks reasonable reads as incorrect.** `gazette.get_act` (reading an act found by a search, to cite it) was judged `incorrect` in three questions. The paging calls were also judged `incorrect` when they are wasteful, not wrong. Its explanations are not stored, so the report cannot show why. The accuracy judge also counted the true statement "the search returned nothing for this window" as a hallucination.

## What Changes

- **Coverage of each source reaches the planner.** The gazette and news servers state the period their data covers in their MCP instructions (one `Coverage:` line, read from the database when the server starts). The gateway keeps that line per server when it opens the session, and the planner receives it with the tool list. No tool call and no database access are added to the agents.
- **Planner rules for dates.** A window for news is used only when the question gives one for the news. "Recent" means the latest days the news covers. The acts' window is never reused for news unless the question asks for it.
- **Executor rules for empty results and counts.**
  - When a search or list returns nothing, the answer states the period searched and, if known, the period the source covers, instead of saying the information does not exist.
  - When a result already gives a count or total, the executor does not page through a list to count again.
- **Judges.**
  - The call judge gets a third label, `unnecessary`, mapped to the step verdict `suboptimal` (wasteful but not wrong). Its rubric says that reading an act or article found in an earlier step, to cite it, is a correct step.
  - Every call judge explanation is stored in the report.
  - The accuracy rubric says that reporting an empty result, with the period searched, is not a hallucination when the tool returned nothing.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agents`: planner date rules, coverage in the plan input, executor rules for empty results and counts.
- `mcp-gateway`: the catalog keeps each server's coverage line.
- `gazette-mcp` and `news-mcp`: a coverage line in the server instructions.
- `tool-access-comparison`: the `unnecessary` call label and its verdict, stored call explanations, and the accuracy rule for empty results.

## Impact

- **Code:** `mcp_servers/gazette.py`, `mcp_servers/news.py` (coverage); `gateway/sessions.py`, `gateway/gateway.py` (coverage in the catalog); `agents/planner.py`, `agents/executor.py` (rules); `evaluation/agents.py`, `evaluation/comparison.py` (judges, verdicts, explanations).
- **Measured:** `make deliverables` (about US$ 0.05) and `make eval-agents` (about US$ 0.04), compared with today's numbers: completion rate 0.4, tool call accuracy 3.2, the hallucination warning on the health question, and about 62,000 tokens on the procurement question.
- **Deliverables:** regenerated at the end.
- **Guardrails touched:** none weakened. Coverage is a date range, read by the server and passed as plain text in the planner's input; it is not tool output and carries no content.

## Out of Scope

- The education portaria question, which is partial for other reasons; it is looked at again once the call explanations are stored.
- Reviewing the topic labels.
- Changing the test set's questions or references.

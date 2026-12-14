# Design

## Context

- Last deliverables run (`app/evals/reports/20261213-173143-deliverables.json`):
  - **health, with tools:** `gazette.list_acts` (topic health, 2026-11-09 to 2026-11-13) returned 50 of 52 acts, 14,904 characters, about 300 per act. The judge listed seven hallucinations, all "not in the visible tool output": acts 1391, 1403, 1413, 1416, 1417, 1454 to 1458, and the claim about edition 12.520.
  - **water, with tools:** one hallucination, act 1528, "not in the visible tool results", from a `gazette.search_acts` result.
  - **health, without tools:** one hallucination, the coverage dates of both sources.
- The executor sees each result as `result_block` renders it: JSON, cut at 12,000 characters with "…[cut: result longer than the limit]".
- The accuracy judge reads `Answer.tool_results`, the raw JSON of each `ok` result, cut at 8,000 characters each and 40,000 in all.
- The citation check takes ids from the whole raw result (`collect_ids`), not from the text shown.
- The graph passes `catalog.coverage` to the executor whether tools are on or off.

## Goals / Non-Goals

**Goals:** the judge and the executor read the same text; the executor knows exactly which items it saw and how to read the rest; the no-tools baseline gets no server data.

**Non-goals:** making the hallucination rule an error in the check; changing the completion judge, the tools' output format or the list limits.

## Decisions

### 1. One rendering, kept for the judge

The text the executor is shown for each result becomes what the run keeps: `Answer.tool_results` stores the rendered text (inside the `<untrusted>` block, without the wrapper), not the raw JSON. The accuracy judge reads that text with a per-result limit equal to the executor's (12,000 characters plus the note) and a total limit of 60,000.

*Alternatives considered:*
- Raising the judge's limit to the full raw result. Rejected: the judge would then see items the executor never saw, and count as correct a description of an act the executor could only have guessed.
- Giving the judge only the results' items that the answer cites. Rejected: it hides what the executor skipped, and needs the judge to trust the citation parser.

### 2. Cut lists between items

When the rendered JSON is longer than the limit and the result holds a list (`acts`, `articles`, `records`, `items`, `groups`), the renderer keeps the other fields, keeps whole items from the start while they fit, and adds a note: `showing N of M <items>; call again with offset=K for the rest`. `M` is the result's `total` when it has one, else the list length; the offset hint appears only when the tool's schema has `offset`. A result without a list is cut at the limit, as now.

*Alternatives considered:*
- Raising `MAX_RESULT_CHARS` to 16,000. Rejected: it fixes this list only; a 200-act list is still cut mid-item.
- Compacting the list rows on the server (dropping `citation` or `edition`). Rejected for now: it changes what every MCP client sees, including Claude Code, for a problem of the agent's view.
- Lowering `list_acts`' default limit. Rejected: more calls for every list, also outside the agent.

### 3. Ids from what was shown

`collect_ids` runs on the items kept, not on the raw result, so the citation check and the judge agree on what the executor could cite.

### 4. Executor rule for partial lists

One rule added to the executor's prompt: when a result says it shows N of M, the answer lists only what it saw and says "N of M"; when the question asks for the whole list, read the rest with the given offset first. This does not contradict the rule against recounting: that rule is about counts a tool already gave, this one is about items to describe.

### 5. No coverage without tools

The graph passes the coverage lines to the executor only when tools are on. The planner already gets none in no-tools mode.

## Measurement

`make deliverables` three times (about US$ 0.05 each) and `make eval-agents` once (about US$ 0.04), compared with run 173143. The rule must hold in all three deliverables runs; choosing the best run is not allowed. Numbers recorded in `docs/agents/deliverables.md`.

## Risks / Trade-offs

- **More calls on long lists.** A question that needs a whole list now pages with `offset`. The step efficiency score can drop for health. Accepted: the answer becomes complete instead of guessed.
- **The judge reads more.** Up to 60,000 characters instead of 40,000 per run: a fraction of a cent more per judged run.
- **Judge variance stays.** Three runs show whether the rule holds steadily; if it still flips, the next step is the judge itself, not more runs.
- **Order with `improve-agent-planning`.** That change is not archived yet and adds the coverage requirements this one relies on. It should be archived first.

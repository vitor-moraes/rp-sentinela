# Proposal

## Why

The brief expects every tool-enabled run to hallucinate no more than the run without tools. The last deliverables run breaks that rule in two questions: health (6 hallucinations with tools, 1 without) and water (1 with, 0 without). Reading the judge's list shows that none of the seven is a made-up fact:

1. **The judge sees less than the executor.** The executor sees each tool result up to 12,000 characters. The accuracy judge sees each result only up to 8,000. The health list of acts is 14,904 characters, so acts 1391, 1403, 1413, 1416, 1417 and 1454 to 1458 reached the executor and were cited correctly, but the judge never saw them and listed them as "not in the visible tool output". The water answer's act 1528 is the same case.
2. **Long results are cut in the middle.** The executor's limit cuts the text at character 12,000, in the middle of an act, with "…[cut: result longer than the limit]". The executor does not know how many acts it saw or how to get the rest, so the health answer says the list "was cut off" and is incomplete for 2026-11-12 and 2026-11-13. The citation check also accepts ids from the part of the result that was cut, which the executor never saw.
3. **The no-tools run gets data from the servers.** The executor receives the servers' `Coverage:` lines even when tools are off, so the no-tools answer states the gazette and news dates. That is server data in a run that must have none, and the judge counts it as a hallucination in the baseline.

## What Changes

- The accuracy judge sees each tool result exactly as the executor saw it: same rendering, same cut, same note. A fact the executor read is never counted as fabricated because the judge read less.
- A long list result is cut between items, never inside one, with a note saying how many items are shown, how many there are, and the `offset` for the rest. Ids are collected only from what was shown.
- The executor lists only the items it saw. When a result shows only part of a list, the answer says how many of how many were shown, and the executor reads the rest with `offset` when the question needs the whole list.
- Without tools, the planner and the executor get no server coverage lines.
- Measured on real data: `make deliverables` three times; the rule must hold in all three.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `tool-access-comparison`: the accuracy judge reads the results as the executor saw them; no-tools runs get no server data.
- `agents`: long list results are cut between items with a note, ids come only from what was shown, and answers list only what was seen.

## Impact

- Code: the result rendering and id collection for the executor, the accuracy judge's input, the coverage passed to the executor in no-tools runs.
- Reports: the tool results kept per run become the text the executor saw.
- Cost: the judge reads up to 12,000 characters per result instead of 8,000 (a few cents per deliverables run). A health-style list may take one or two more calls when the question needs every item.
- Not in scope: making the check's hallucination rule an error (it stays a warning), the completion judge, and the topic labels.

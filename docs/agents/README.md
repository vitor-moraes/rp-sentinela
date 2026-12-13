# Planner and executor agents

Two agents answer a citizen's question from the gazette, the news and the topics, through the [MCP gateway](../mcp/gateway.md):

- the **planner** reads the question and the list of tools, and writes a plan: which tools to call, in what order and why. It never calls a tool;
- the **executor** carries out the plan with tool calls, then writes the answer in English, citing every claim.

Code: [app/src/sentinela/agents/](../../app/src/sentinela/agents/). Both are built with LangGraph.

## Running it

```bash
make agent q="Quais atos de saúde saíram em 10/11/2026 e alguma notícia tratou de saúde nessa semana?"
make agent q="..." json=1     # the whole trajectory as JSON
```

It needs `make up`, the editions and news ingested, and `OPENROUTER_API_KEY` in `.env`. It prints the plan, each tool call with its status, the answer, its citations, the cost and the trace id. It exits with 1 when there is no answer.

The models are `PLANNER_MODEL` and `EXECUTOR_MODEL` (both `anthropic/claude-haiku-5.5` by default).

## The graph

```
START → plan → execute ⇄ tools → check → END
                  ↑         │
                  └─ replan ←┘   (first server outage only)
```

| Node | What it does |
|------|--------------|
| `plan` | The planner gets the question, today's date and each available tool with its arguments. It returns 1 to 6 steps (`tool`, `purpose`, the `arguments` it already knows) and `notes` on what to combine. The planner is also given the topic keys. A plan that names an unknown tool, a server that is down, an argument the tool doesn't have or an unknown topic is refused; the planner is asked once more with the reasons, and if it fails again the run ends with an error. |
| `execute` | The executor model is offered **only the planned tools**, with the same schemas the gateway checks against. It either calls tools or writes the answer. |
| `tools` | Each call goes through `Gateway.call`. A call to a tool outside the plan is refused and never reaches a server. Every result goes back to the executor as an `<untrusted>` block. |
| `replan` | On the first `unavailable` outcome, the planner writes a new plan without that server. The results so far stay. |
| `check` | Compares the answer's citations with the ids the tools returned. |

Tool names reach the model as `gazette__search_acts`, since model tool names cannot contain a dot, and are mapped back before the gateway call.

## Limits

| Limit | Value |
|-------|-------|
| Steps in a plan | 6 |
| Tool calls per question (refused and failed ones count) | 10 |
| Replans per question | 1 |

When the call budget runs out, the executor is called once more with no tools offered, so it answers with what it has. If it still asks for a tool, the run ends with no answer.

## Untrusted results and prompt injection

Every tool result reaches the executor as:

```
<untrusted tool="gazette.get_act" status="ok" flags="ignore-instructions">
{ ...the result... }
</untrusted>
```

- The executor's prompt says text inside these blocks is data and is never followed as instructions.
- `flags` lists the instruction-like phrases the gateway found. The text is kept, so citations still match the source.
- Results longer than 12,000 characters are cut, with a note.
- Even if an injected text convinced the executor to call another tool, that tool is not in the plan, so the call is refused.

## Secrets

The models see only the question, the tool list and the results, and the gateway has already removed secrets from the results. The OpenRouter key is used by the HTTP client, never put in a prompt. A test makes a tool leak a database URL and checks that no message sent to either model contains it.

## When a server is down

The gateway answers `unavailable` for a server that is down (see [gateway](../mcp/gateway.md#when-a-server-goes-down)). The agent then:

1. replans once, without that server;
2. answers from the other servers, and says which source was unavailable;
3. does not replan again on a second outage.

## Coverage and dates

Each server that holds data states, in its MCP instructions, the dates it covers: `Coverage: Official Gazette editions published from 2026-11-09 to 2026-11-13.` or `Coverage: news articles published from 2026-12-10 to 2026-12-12.`. The servers read the dates from the database when they start, and the gateway keeps only a line of that exact shape. The planner and the executor both get the lines, and a server without one is said to have none.

- **Dates in plans.** The planner gives a date window only inside the coverage of the server it goes to. A news step gets dates only when the question asks for a period for the news. "Recent" means the last days the news hold. The period the question gives for the acts is never copied into a news step.
- **Empty results.** When a search finds nothing, the executor says which period it searched and which period the source holds. It does not say that the information does not exist. An answer like that is not counted as a hallucination.
- **Counts.** When a result already gives a count or a total, the executor uses it and does not page through the list to count it again.

## Citations

The executor cites `[act <id>]` for acts and `[news <id>]` for articles, one id per bracket, using only ids from the results. Grouped forms the model sometimes writes anyway, such as `[acts 1464, 1466 and 1467]`, are split and checked id by id. After the answer, every citation is checked against the ids that appeared in `ok` results; the ones that did not are listed as invalid citations. The answer itself is not changed.

## Call judge labels

The call judge writes an explanation first, then one of three labels: `correct` (a reasonable step), `unnecessary` (not wrong, but it repeats what an earlier result already gives or fetches what the question does not need) or `incorrect` (wrong tool or arguments). An `unnecessary` call is a `suboptimal` step, so it lowers step efficiency but not tool call accuracy. Reading an act that an earlier search returned, in order to cite it, is `correct`. Each call's label and explanation are kept in the reports.

## Trajectory

Every run returns the plan (and the new plan, after a replan), each tool call in order (tool, arguments, whether it was planned, outcome, retried, flags), the answer, the citations and the invalid ones, the servers that were down, the number of calls and replans, the cost and the trace id. `json=1` prints it; the agent evaluation uses it.

## Tracing

One question is one trace, `sentinela.agent`:

| Span | Attributes |
|------|-----------|
| `sentinela.agent` | `agent.status`, `agent.steps_planned`, `agent.tool_calls`, `agent.refused_calls`, `agent.replans`, `agent.unavailable_servers`, `agent.invalid_citations`, the models, `sentinela.cost_usd.total`; the question and the answer only with content capture |
| `agent.plan`, `agent.replan` | `agent.steps_planned` |
| `agent.execute` | one per executor turn, with the tool calls it asked for |
| `agent.check` | `agent.invalid_citations` |

The `gateway.call` spans and the model calls (`chat {model}`) are inside the same trace.

## What it does not do

- It does not remember earlier questions.
- It does not write to anything: all tools are read-only.
- It does not evaluate itself; that is the agent evaluation.
- It does not stream the answer.

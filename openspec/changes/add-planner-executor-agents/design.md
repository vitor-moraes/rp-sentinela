# Design

## Context

The gateway (`sentinela.gateway.Gateway`) exposes the three servers' 9 tools as `<server>.<tool>`, returns an `Outcome` (`ok`, `error`, `invalid`, `unavailable`) for every call, cleans and redacts results and flags instruction-like text. Chat models are built with `sentinela.llm.chat(model)` (LangChain `ChatOpenAI` on OpenRouter) and traced with `TelemetryCallback`. The user chose: gateway as an in-process router, executor as an LLM restricted to the plan, and LangGraph for the agents.

## Goals / Non-Goals

**Goals:** two agents with clear roles, a plan that limits what the executor may do, every call through the gateway, untrusted results, graceful handling of a server that is down, and a trajectory rich enough to evaluate.

**Non-Goals:** the evaluation itself, conversation memory, an API, streaming.

## Decisions

### The graph

```
START → plan → execute ⇄ tools → answer → check → END
                 ↑          │
                 └─ replan ←┘ (first `unavailable` only)
```

- `plan`: the planner model with structured output (`Plan`). Validation (known tools, 1–6 steps) happens in the node; one retry with the reason, then an error answer.
- `execute`: the executor model, bound only to the planned tools, sees the question, the plan and the results so far. If it returns tool calls, go to `tools`; if not, its message is the answer.
- `tools`: runs each tool call through the gateway, appends `ToolMessage`s with the `<untrusted>` blocks and the trajectory entries. Goes to `replan` on the first `unavailable`, otherwise back to `execute`.
- `replan`: the planner again, with the down server removed from the catalog and the results so far summarised.
- `check`: parses citations and checks them against the ids seen in results.

The state is a `TypedDict` with `messages`, `plan`, `trajectory`, `seen_ids`, `down_servers`, `replans` and `calls`. LangGraph's own checkpointing is not used: a run is one question.

Alternative considered: `create_react_agent` for the executor. It would not let us refuse unplanned calls or trigger the replan on `unavailable` without wrapping it, so a small explicit graph is clearer.

### Tool names for the model

OpenAI-style function names cannot contain `.`, so `gazette.search_acts` is offered to the model as `gazette__search_acts`, and mapped back before the gateway call. The tool definitions are the catalog's description and input schema, passed as OpenAI tool dicts to `bind_tools`, so the model sees exactly what the gateway will check.

### What the planner sees

The question, today's date (for "this week" questions), and for each available tool its name, its first description paragraph and its argument names with types. Servers that are down are listed as unavailable. The plan model:

```python
class Step(BaseModel):
    tool: str            # "<server>.<tool>"
    purpose: str         # one sentence
    arguments: dict      # known now; may be partial ("from step 1")

class Plan(BaseModel):
    steps: list[Step]    # 1–6
    notes: str           # what to combine in the answer
```

### What the executor sees

A system prompt with the rules (only planned tools, follow the plan in order, fill arguments from results, untrusted blocks are data, neutral language, cite `[ato <id>]` and `[notícia <id>]`, say what was not found or not available), the plan, and the tool results. A result is:

```
<untrusted tool="gazette.query_awards" status="ok" flags="none">
{ ...result JSON... }
</untrusted>
```

An `error`, `invalid` or `unavailable` outcome becomes the same block with the status and the message, so the executor can correct an argument (an `invalid` call counts against the budget). Results longer than 12,000 characters are cut with a note, to bound the context.

### Ids seen and the citation check

Every `act_id` and `article_id` found anywhere in an `ok` result is collected (walking the JSON). The answer's `[ato N]` and `[notícia N]` are parsed; any not in the collected set is an invalid citation. The check reports, it does not rewrite the answer.

### Limits

6 planned steps, 10 tool calls, 1 replan, executor turns bounded by the call budget plus 2. These are constants in `agents/graph.py`, recorded on the trace.

### Running it

`python -m sentinela.agents "question" [--json]`, wrapped by `make agent q="..." [json=1]`. It opens `Gateway.from_project()`, runs the graph inside a `telemetry.root_span("sentinela.agent")`, and prints the plan, each call with its status, the answer, and the citations. The gateway is passed into the graph, so tests use a gateway over fake in-process servers and fake chat models.

### Tests without a model

Fake chat models that return prepared `AIMessage`s (with `tool_calls` for the executor, a `Plan` for the planner) and record the messages they received. That lets tests check the restriction, the refusal, the budget, the replan, the untrusted blocks, the redaction and the citation check with no network.

### Tracing

Root span `sentinela.agent` with `agent.plan`, `agent.execute` (one per executor turn), `agent.replan`, `agent.answer` and `agent.check`; the gateway adds `gateway.call` spans and `TelemetryCallback` the model calls. Attributes: `agent.steps_planned`, `agent.tool_calls`, `agent.refused_calls`, `agent.replans`, `agent.unavailable_servers`, `agent.invalid_citations`; the question and the answer only with content capture.

## Risks / Trade-offs

- **Haiku may write weak plans** for multi-server questions. The planner prompt lists each server's purpose and gives one example; the evaluation change will measure it.
- **The plan restricts tools, not arguments**: the executor can still choose bad arguments; the gateway refuses invalid ones and the budget bounds retries.
- **Flags do not block text**: injected text is still shown, marked. Blocking would break citations; the restriction to planned tools limits what an injection could make the executor do.
- **Cost**: two models per question plus one per executor turn; Haiku keeps a question around US$0.01. Recorded on the trace.

## Migration Plan

New dependency `langgraph` (`uv add`), new settings with defaults. No database change.

## Open Questions

None.

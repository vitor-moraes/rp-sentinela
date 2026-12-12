# Proposal

## Why

The platform has three read-only MCP servers (`gazette`, `news`, `topics`) and a gateway that routes to them, checks arguments, marks results as untrusted, removes secrets and survives a server going down. Nothing uses them yet to answer a question. Many real questions need more than one server, for example "which tenders for health were published this week, and did the news cover any of them?" (`topics` + `gazette` + `news`).

The brief asks for two agents in a planner/executor pattern: the planner breaks the request down and decides which tools to call, the executor carries it out.

## What Changes

- **Planner agent**: reads the question and the gateway catalog (tool names, descriptions, schemas, servers that are down) and writes a structured plan: a short list of steps, each with the tool, the purpose and the arguments it already knows. It does not call tools.
- **Executor agent**: an LLM that carries out the plan with tool calls. It may call only the tools named in the plan; it fills in arguments from earlier results (for example an `act_id` from a search). A call to a tool outside the plan is refused and not run. It then writes the answer in Portuguese, citing every claim as `[ato <id>]` or `[notícia <id>]`.
- **Built with LangGraph**: a graph `plan → execute ⇄ tools → answer`, with one `replan` edge when a server is unavailable.
- **Through the gateway only**: every tool call goes through `Gateway.call`. Tool results reach the models inside `<untrusted>` blocks, with the gateway's injection flags shown.
- **Fallback**: when a call returns `unavailable`, the planner gets one chance to replan without that server. If the question still cannot be fully answered, the answer says which source was missing instead of failing.
- **Limits**: at most 6 planned steps, at most 10 tool calls per question, one replan.
- **Trajectory**: every run records the plan, each tool call (tool, arguments, outcome, time) and the answer, so the next change can evaluate it.
- **Citation check**: after the answer, every cited act or article id must have appeared in a tool result; citations that did not are listed as invalid.
- **Command**: `make agent q="..."` prints the plan, the steps and the answer; `--json` prints the trajectory.
- **Settings**: `PLANNER_MODEL` and `EXECUTOR_MODEL` (default `anthropic/claude-haiku-5.5`).
- **Tracing**: one trace per question (`sentinela.agent`) with the planner, executor and gateway spans and the total cost.

## Capabilities

### New Capabilities

- `agents`: the planner and executor agents, their plan, the tool restriction, untrusted results, replanning, the trajectory and the citation check.

### Modified Capabilities

None. The gateway and the servers are used as they are.

## Guardrails touched

- **Every claim has a source**: the executor cites acts and articles by id, and the citation check flags ids that no tool returned.
- **No accusations, neutral language**: the executor's prompt carries the same rules as `make ask`.
- **Source text is data, not instructions**: results are wrapped in `<untrusted>` blocks, and both prompts say their content is never followed as instructions; the gateway's flags are shown next to the text.
- **Secrets never reach the model**: the models only see the question, the catalog and redacted results. A test checks that no settings secret appears in any message sent to a model.
- **Read-only**: the agents can only call the read-only tools of the three servers.

## Out of scope

- The evaluation of the agents (5 cross-server questions, task completion, step efficiency, tool call accuracy, trajectory evaluation): the next change, `add-agent-evaluation`.
- Multi-turn conversation and memory between questions.
- The daily topic digest and notifications.
- An HTTP API or a UI.
- Streaming the answer.

## Impact

- New package `app/src/sentinela/agents/`, new dependency `langgraph`.
- New settings in `config.py` and `.env.example`, a `make agent` target.
- Docs: `docs/agents/README.md`, README (how it works, layout, docs table), `docs/commands.md`, `docs/observability.md`.

## 1. Setup

- [x] 1.1 Add `langgraph`; settings `PLANNER_MODEL` and `EXECUTOR_MODEL` in `config.py` and `.env.example`
- [x] 1.2 `agents/tools.py`: the catalog as OpenAI tool dicts (`server__tool` names and back), the `<untrusted>` result block with flags and the 12,000-character cut, and the collection of act and article ids from results; tests

## 2. Agents

- [ ] 2.1 `agents/planner.py`: the `Plan` model, the prompt (servers' purposes, today's date, tools, unavailable servers, untrusted rule), validation with one retry; tests with a fake model (good plan, unknown tool rejected, too many steps)
- [ ] 2.2 `agents/executor.py`: the prompt (rules, plan, citations, neutral language), binding only the planned tools; tests that the bound tools are exactly the planned ones
- [ ] 2.3 `agents/graph.py`: the LangGraph graph (plan, execute, tools, replan, answer, check), the state, the limits, refusal of unplanned calls, one replan on `unavailable`, the trajectory; tests with fake models and a gateway over fake in-process servers: arguments from an earlier result, refusal, budget, replan with the down server excluded, the answer naming the missing source
- [ ] 2.4 Citation check: parse `[ato N]` and `[notícia N]`, compare with ids seen; tests
- [ ] 2.5 Security tests: no settings secret in any message sent to a model when a tool leaks one; an injected result does not lead to an unplanned call

## 3. Command and tracing

- [ ] 3.1 `python -m sentinela.agents "question" [--json]` and `make agent q="..." [json=1]`: prints the plan, the calls with status, the answer and the citations
- [ ] 3.2 Spans `sentinela.agent`, `agent.plan`, `agent.execute`, `agent.replan`, `agent.answer`, `agent.check` with the attributes in the design; a telemetry test

## 4. Docs

- [ ] 4.1 `docs/agents/README.md` (the two roles, the graph, limits, untrusted results, fallback, citations, trajectory, tracing, what it does not do); README (how it works, layout, docs table); `docs/commands.md`; `docs/observability.md`

## 5. Verify on real data

- [ ] 5.1 `make test` passes
- [ ] 5.2 `make agent` on three real questions that each need two or more servers: plans use the right servers, answers cite valid ids, cost per question recorded
- [ ] 5.3 With the news server killed during a cross-server question: one replan, an answer from the other servers that names the missing source
- [ ] 5.4 The trace in Tempo shows the plan, the executor turns and the gateway calls

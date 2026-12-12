# Proposal

## Why

The planner and executor agents forget everything between questions. A follow-up such as "and in the previous month?" has nothing to refer to, and what a citizen asked last week is lost. The brief asks for two memory types: **in-context memory for the active session** and **a vector store for episodic memory across sessions**, with one scenario that seeds information in a session and another that recalls it in a new one.

## What Changes

- **Session memory (in context).** The agent graph gets a LangGraph checkpointer keyed by a session id (`thread_id`). Each turn's question, answer and citations are added to the session's history, and the last turns (at most 5, at most 4,000 characters) are given to the planner and the executor, so a follow-up question can be resolved. The checkpointer is Postgres (`AsyncPostgresSaver`), the same one the digest workflow already uses, so a session survives between commands.
- **Episodic memory (across sessions).** After each answered turn, an episode is stored in a new table `agent_episodes` in pgvector: the question, a short excerpt of the answer, the citations, the session id, the date, and the embedding of question and answer. Before planning, the agent searches the episodes of *other* sessions most similar to the question (at most 3, above a minimum similarity) and gives them to the planner and executor.
- **Memory is untrusted data.** Recalled turns and episodes are wrapped in a `<memory>` block, like tool results in `<untrusted>`: the models are told it is data, never instructions, and that facts from memory must be checked with the tools before being stated as current. Citations must still come from this turn's tool results.
- **No secrets, no raw personal data in memory.** Episodes are stored after the CPF masking already used at ingestion; settings and keys never reach the stored text.
- **Commands.**
  - `make agent q="..." [session=<id>] [memory=off]`: a new session by default (its id is printed); `session=` continues one; `memory=off` turns off both memories, for comparisons.
  - `make chat [session=<id>]`: several questions in one session, interactively.
  - `make memory-forget session=<id>`: deletes a session's episodes and checkpoints.
- **Tracing.** Spans `agent.memory.recall` and `agent.memory.store`, and attributes `agent.session_id`, `agent.memory.turns` and `agent.memory.episodes` on the `sentinela.agent` trace.
- **Seed and recall scenarios.** Two scenarios in a small test set: one session states a fact (seed), a new session asks a question that needs it (recall). They run in the tests with fake models and once on real data.

## Capabilities

### New Capabilities

- `agent-memory`: session history kept in a checkpointer, episodic memory in pgvector, how both reach the agents as untrusted data, the commands to use and forget them, and their tracing.

### Modified Capabilities

None. The agents keep their rules; memory is added as extra context.

## Impact

- **Code:** `sentinela/agents/graph.py` (state, recall and store nodes), `planner.py` and `executor.py` (memory block in the prompts), `runner.py` and `__main__.py` (session, `--no-memory`, chat mode), new `sentinela/agents/memory.py`.
- **Database:** migration `0009` adds `agent_episodes` with an HNSW index on the embedding. The checkpointer tables already exist (created by LangGraph for the digests).
- **Cost:** one embedding per turn for recall and one for storage; prompts grow by at most the history and 3 episodes.
- **Guardrails touched:** prompt injection (memory is a new channel into the prompts, handled as untrusted), secrets and personal data (masking before storage). The approval gate is not touched: writing memory is the agent's internal state, not a tool action, so it does not go through the gateway.

## Out of Scope

- Memory for the digest workflow.
- Summarizing long sessions with a model; old turns past the limit are simply left out.
- Expiring episodes automatically; they are deleted only with `make memory-forget`.
- Sharing memory between users; there is one user, the person at the terminal.
- The ReAct agent and the benchmark across architectures (later changes); `memory=off` is added now so they can compare.

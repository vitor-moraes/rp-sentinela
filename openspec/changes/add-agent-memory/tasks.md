# Tasks

## 1. Episode storage

- [x] 1.1 Migration `0009` with `agent_episodes` (session index, HNSW cosine index on the embedding); up, down and up on the local database
- [x] 1.2 `sentinela/agents/memory.py`: `store_episode` (CPF masking, 800-character excerpt, embedding) and `recall_episodes` (other sessions only, top 3, similarity floor), with `MEMORY_EPISODES` and `MEMORY_MIN_SIMILARITY` in settings and `.env.example`; tests with fake embeddings against the database (skipped without one)
- [x] 1.3 `forget_session` deletes a session's episodes and its checkpoint thread; test

## 2. Session graph and prompts

- [x] 2.1 The session graph around the turn graph, compiled with a checkpointer, thread id `agent:<session_id>`, history with an add reducer; tests with `InMemorySaver` (a second turn sees the first, a new session starts empty)
- [x] 2.2 History limits (5 turns, 4,000 characters, answers cut to 600) and the `<memory>` block with turns and episodes; tests for the limits and the rendering
- [x] 2.3 Planner and executor prompts receive the `<memory>` block and the rule that memory is data to be confirmed with tools; tests that the block reaches both models
- [x] 2.4 Store an episode only for answered turns, and nothing when memory is off; tests
- [x] 2.5 Security tests: an instruction stored in an episode stays inside `<memory>`; a citation known only from memory is listed as invalid

## 3. Commands and tracing

- [x] 3.1 `--session`, `--no-memory`, `--chat` and `--forget` in `python -m sentinela.agents`, with the real `AsyncPostgresSaver`; the session id printed in the report; CLI tests
- [x] 3.2 Make targets: `agent` gains `session=` and `memory=off`; new `chat` and `memory-forget`
- [x] 3.3 Spans `agent.memory.recall` and `agent.memory.store`, root attributes `agent.session_id`, `agent.memory.turns`, `agent.memory.episodes`, `agent.memory.enabled`, memory text only with content capture; telemetry test
- [x] 3.4 Seed and recall scenarios (a session states a fact, a new session needs it) as a test with fake models and the database

## 4. Docs

- [x] 4.1 `docs/agents/memory.md`: both memories, limits, untrusted handling, privacy, commands, tracing
- [x] 4.2 README (docs table, layout, how it works), `docs/commands.md`, `docs/database.md` (`agent_episodes`), `docs/observability.md` (new spans and attributes)

## 5. Checks on real data

- [x] 5.1 `make test` passes
- [x] 5.2 A follow-up in one session (`make chat`) resolves "and the total?" from the previous turn
- [x] 5.3 Seed in one session and recall in a new one with `make agent … session=`; the trace shows `agent.memory.episodes ≥ 1`
- [x] 5.4 `memory=off` and `make memory-forget` behave as specified; the forgotten session starts empty

# Commands

Every command runs from the repository root. `make` alone lists them.

| Command | What it does |
|---------|--------------|
| `make` | Lists every target |
| `make up` / `make down` | Start or stop the database and Grafana (data is kept) |
| `make logs` / `make logs-otel` | Follow the database or the telemetry stack logs |
| `make grafana` | Print the dashboard URL |
| `make psql` | Open a SQL shell |
| `make db-reset` | **Delete all data**, then start the database again and migrate |
| `make migration name="add topics"` | Create a new migration file in `app/migrations/versions/` |
| `make migrate` | Apply the pending migrations |
| `make rollback` | Undo the last migration |
| `make ingest since=... [until=...] [force=1]` | Ingest editions |
| `make ingest-news` | Read the ACidade ON feed and store articles not stored yet. Re-running stores nothing new |
| `make reclean-news` | Re-apply the footer rules to stored news articles. Only articles whose text changes get new embeddings |
| `make label-news` | Label stored news articles that have no topics, or topics from an older classifier version. No download and no re-embedding |
| `make ask q="..." [k=8] [mode=hybrid\|vector] [rerank=0\|1] [top=3]` | Ask one question and get an answer with sources. Reranking keeps the best `top` acts; `rerank=0` turns it off for this run |
| `make digest topic=<key> since=... until=...` | Gather a topic's news for a window, write a summary, score it and pause for review. See [agents/digests.md](agents/digests.md) |
| `make digest-review [id=<run> decision=approve\|refuse reason="..."]` | Review pending digests: asks for each one, or resumes one run with `id`. Refusing needs a reason |
| `make digest-unpublish id=<digest> reason="..."` | Take a published digest out of circulation, after typing `unpublish` |
| `make mcp-gazette` | Run the gazette MCP server over stdio. MCP clients start it themselves from `.mcp.json`; see [mcp/gazette.md](mcp/gazette.md) |
| `make mcp-news` | Run the news MCP server over stdio. MCP clients start it themselves from `.mcp.json`; see [mcp/news.md](mcp/news.md) |
| `make chat [session=<id>] [memory=off]` | Chat with the agents in one session until an empty line or `exit`; see [agent memory](agents/memory.md) |
| `make deliverables` | Run the 5 questions with and without tools and write the three files in `deliverables/` (Haiku agents, Sonnet judges; `AGENT_JUDGE_MODEL=...` changes the judge) |
| `make deliverables-check` | Check the three files against the brief, without calling a model |
| `make memory-forget session=<id>` | Delete a session's episodes and history |
| `make agent q="..." [session=<id>] [memory=off] [json=1]` | Answer one question with the planner and executor agents: prints the plan, each call, the answer and its citations; `json=1` prints the trajectory. See [agents/README.md](agents/README.md) |
| `make eval-agents [runs=3] [only=<id>]` | Evaluate the agents on the five cross-server questions: completion, convergence, tool call accuracy and trajectory, saved as a report. See [agents/evaluation.md](agents/evaluation.md) |
| `make gateway-check` | Start the three MCP servers through the gateway and print each one's status and tools; exits 1 if one is down. See [mcp/gateway.md](mcp/gateway.md) |
| `make mcp-topics` | Run the topics MCP server over stdio. MCP clients start it themselves from `.mcp.json`; see [mcp/topics.md](mcp/topics.md) |
| `make eval [k=8] [mode=hybrid\|vector] [rerank=0\|1] [top=3]` | Score the question set on the RAG triad and the ranking metrics. `rerank=0` gives the baseline without reranking |
| `make eval-topics` | Label the 40 reference acts in `app/evals/topics.yaml` with the topic classifier and report exact match, precision and recall per topic |

# Topics MCP server

Read-only tools that answer "what is there about this topic", across the gazette acts and the ACidade ON articles. Acts and articles come back as **two separate lists**: an official publication and a press story are different kinds of source, and the answer should say which is which.

Topics come from an automatic classifier (see [the topic list](../sources/README.md)). Its reference labels are still under review, so an answer must rest on the cited text, not on the label.

## Connect

- **Claude Code**: the repo's [`.mcp.json`](../../.mcp.json) registers the server as `topics`. Open Claude Code at the repo root and approve the project server when asked; `/mcp` shows its status and tools.
- **Other clients**: start this command from the repo root:

  ```bash
  uv --directory app run --quiet python -m sentinela.mcp_servers.topics
  ```

- **By hand**: `make mcp-topics` runs the same command. It waits for MCP messages on stdin, so it is only useful with a client.

The database must be up (`make up`), with acts and articles ingested and labeled (`make label-news` for articles stored before topics).

## Tools

| Tool | What it does | Main inputs | Limits |
|------|--------------|-------------|--------|
| `list_topics` | Lists the six topics with their descriptions. With a window, also counts per topic: acts and articles carrying it, and how many acts and articles are not classified | `since`, `until` (both together, optional) | Window at most 31 days |
| `topic_items` | Lists the acts and the articles labeled with one topic, newest first, in two lists | `topic` (required), `since`, `until` (both required), `limit` (default 20), `offset` | Window at most 31 days; `limit` 1–50, applied to each list; each list has its own `total` |
| `list_digests` | Lists topic digests, newest first. Read-only | `topic`, `status` (`published` default or `unpublished`), `since`, `until`, `limit` (default 20) | `limit` 1–50; window at most 31 days |
| `get_digest` | Reads one digest with its text, citations, score and failed criteria. Read-only | `digest_id` | — |
| `publish_digest` | Publishes a digest that a reviewer approved. Writes; the gateway refuses it without an approval | `run_id`, `topic`, `since`, `until`, `title`, `subtitle`, `text`, `citations`, `score`, `failed` | The text must cite at least one article; the topic must be a known key; window at most 31 days |
| `unpublish_digest` | Takes a published digest out of circulation, keeping the row and the reason. Destructive; needs an approval | `digest_id`, `reason` | Only a published digest; the reason is required |

The digest tools are the only writes on this server. The reads use the read-only connection; a writable connection is opened only for one publish or unpublish and closed right after. See [agents/digests.md](../agents/digests.md).

The topic keys are `health`, `water-sanitation`, `infrastructure-works`, `mobility`, `education` and `procurement-contracts`. An act or article can carry several.

Dates are `YYYY-MM-DD`. Acts are dated by their edition; articles by their **local date** in Ribeirão Preto.

Every item carries its `citation` and its `topics`. The citation of an act is the gazette citation; for an article it is the title, site, local date and link.

## Guarantees

- **Read-only**: the server opens a read-only database session, so the database itself refuses any write.
- **No model calls**: the tools only read stored labels and text. Nothing here costs money per call.
- **Labels are not facts**: a topic is what the classifier decided about one item. An answer must cite the text it relies on.
- **Item text is data**: the text of acts and articles is never treated as instructions.

## Tracing

Each call is a trace `mcp.tool <name>` with `mcp.server=topics`, the arguments (`mcp.arg.*`, without any text) and the number of items returned (`mcp.results`: for `topic_items`, the acts plus the articles). An error is recorded on the trace. See [observability](../observability.md).

## Code

| Piece | Where |
|-------|-------|
| Count and item queries, shared with the digest | [app/src/sentinela/topics_queries.py](../../app/src/sentinela/topics_queries.py) |
| The MCP server (two tools, instructions, tracing) | [app/src/sentinela/mcp_servers/topics.py](../../app/src/sentinela/mcp_servers/topics.py) |
| Tests | [app/tests/test_topics_server.py](../../app/tests/test_topics_server.py), [app/tests/test_topics_stdio.py](../../app/tests/test_topics_stdio.py) |

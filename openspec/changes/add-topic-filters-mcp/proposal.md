# Proposal

## Why

Acts and news articles now carry topics, but nothing can ask for them: the gazette and news MCP tools cannot filter by topic and do not return the topics they hold. The Q&A agent needs "what did the city publish about water this week", and the daily digest needs, for one topic and one day, every act and every article. Both are the same read: items of one topic in a window, from both sources, with citations.

## What Changes

- `search_acts` and `list_acts` (gazette) and `search_news` and `list_news` (news) take an optional `topic`, one of the six keys. Only items labeled with that topic are returned; items not yet classified are left out.
- Every act and article reference returned by these servers carries its `topics` (a list, possibly empty), or `null` when the item is not classified yet.
- Hybrid retrieval (dense and keyword) accepts the topic filter, so `search_acts` filters before reranking and `top_n` stays full.
- A third read-only stdio server, `topics`, with two tools:
  - `list_topics`: the six topics (key, label, description) and, for an optional window, how many acts and articles carry each one, plus how many items are not classified.
  - `topic_items`: for one topic and a window of at most 31 days, the acts and the articles labeled with it, newest first, each with its citation and paginated per source.
- `make mcp-topics`, an entry in `.mcp.json`, traces `mcp.tool <name>` with `mcp.server=topics`, and docs.

**Out of scope**

- Several topics in one filter. One key covers the digest and the agent; a list can come later.
- Linking a news story to a specific act. `topic_items` puts them side by side; matching them is a later change.
- Relabeling or reviewing labels from the MCP. The servers stay read-only.
- The agents themselves (Q&A and digest).

**Guardrails touched**

- *Every claim has a source*: every item from `topic_items` carries its citation; counts in `list_topics` are counts, not claims.
- *A topic is a label, not a fact*: tool descriptions say topics come from an automatic classifier whose reference labels are still under review, so an answer must not say "the city did X about water" from the label alone, only from the cited text.
- *Read-only*: the new server uses the same read-only session as the other two.
- *News is press*: articles and acts are returned in separate lists, never merged into one, so a reader never mistakes a news story for an official act.

## Capabilities

### New Capabilities

- `topics-mcp`: the topics server, its two tools, limits, citations, read-only access and tracing.

### Modified Capabilities

- `gazette-mcp`: topic filter on `search_acts` and `list_acts`; topics on every act reference.
- `news-mcp`: topic filter on `search_news` and `list_news`; topics on every article reference.
- `gazette-retrieval`: retrieval accepts a topic filter.

## Impact

- **Code**: `rag/retrieval.py` and `rag/keyword.py` (topic filter), `gazette/queries.py` and `news/queries.py` (filter and `topics` on references), the two servers, a new `topics/queries.py` and `mcp_servers/topics.py`.
- **Database**: none. Migration `0006` already added the columns and GIN indexes.
- **Cost**: `list_topics` and `topic_items` make no model calls. Search with a topic costs the same as without.
- **Config**: `.mcp.json` gains `topics`; `make mcp-topics`.
- **Docs**: `docs/mcp/topics.md`, the topic filter in `docs/mcp/gazette.md` and `docs/mcp/news.md`, README, `docs/commands.md`, `docs/observability.md`.

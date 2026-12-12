# Design

## Context

See proposal.md. Migration `0006` added `topics`, `topics_model` and `topics_version` to `acts` and `news_articles`, with a GIN index on each `topics`. The gazette server builds act references from `_REF_COLUMNS` in `gazette/queries.py`; `search_acts` goes through `rag.retrieval.retrieve`, which combines a pgvector query (`_VECTOR_SQL`) and an in-memory BM25 index (`rag/keyword.py`) before reranking. The news server builds references from `_Row` in `news/queries.py`. Both servers share `mcp_servers/common.py` (`ConnectionHolder`, `make_traced`) and `errors.QueryError`.

## Goals / Non-Goals

**Goals:** filter by one topic in the four list and search tools; return topics on every reference; one new server that reads both sources by topic for the digest and the agent.

**Non-Goals:** several topics per filter, news-to-act matching, label review, the agents.

## Decisions

1. **One topic per filter, validated against `topics.KEYS`.** A shared `check_topic(value)` in `sentinela/topics.py` returns the key or raises `QueryError` listing the six keys. One key is what the digest asks per run; a list would add an any/all question nobody needs yet.

2. **SQL filter with the array operator.** `%(topic)s::text IS NULL OR a.topics @> ARRAY[%(topic)s]::text[]`. `@>` uses the GIN index; `= ANY(topics)` does not. A NULL `topics` never matches, so unclassified items drop out of a filtered call, as the spec says.

3. **Retrieval filters before reranking.** `retrieve(..., topic=None)` passes the topic to `_VECTOR_SQL` and to `KeywordIndex.search`. The keyword index stores each chunk's act topics (`frozenset`) next to `act_type`. Its cache key is the chunk count and max id; act topics are only written at ingestion, which replaces chunks, so the key still changes whenever topics change. Filtering after reranking was rejected: it would return fewer than `top_n` acts.

4. **`topics` on references, `None` when not classified.** `ActRef` and `NewsRef` gain `topics: list[str] | None`. `_REF_COLUMNS` and the news row add `a.topics`. For `search_acts`, whose references come from retrieval `Source` objects that do not carry topics, the server reads the topics of the returned act ids in one query, so the `Source` shape (a spec requirement of `gazette-retrieval`) does not change.

5. **A third server rather than more tools on the other two.** `topic_items` reads both tables; putting it in the gazette or news server would break each server's single-source rule and the "news is press" separation in the tool descriptions. The queries live in `sentinela/topics_queries.py` (plain functions the digest cron can call without MCP), the adapter in `mcp_servers/topics.py`, using `common.make_traced("topics", ...)`.

6. **Separate lists, separate pagination.** `topic_items` returns `{acts: {items, total, limit, offset}, news: {items, total, limit, offset}}` with `limit` 1 to 50 (default 20) applied to each list. One merged, date-sorted list was rejected: it mixes official acts with press, and one shared offset cannot page two tables well.

7. **Reuse the existing reference builders.** Act items are `ActRef` (gazette queries) and article items are `NewsRef` (news queries), so citations have one format everywhere. Article days use the same `America/Sao_Paulo` local-day SQL as `list_news`.

8. **`list_topics` counts with one query per source.** `SELECT t, count(*) FROM acts ... CROSS JOIN LATERAL unnest(topics) t GROUP BY t`, plus `count(*) FILTER (WHERE topics IS NULL)` for unclassified. Without a window it skips the counts and returns only the six definitions, which needs no database.

9. **Tool text states what a topic is.** Instructions: topics are automatic labels whose reference set is still under review; acts are official publications, articles are press; answers rely on the cited text. The same sentence goes into the gazette and news tool descriptions where `topic` is documented.

## Risks / Trade-offs

- **Draft labels.** The classifier scores 0.525 exact match on acts and 0.8 on news against labels not yet reviewed. A filtered call can miss items or include wrong ones. Mitigation: the tool text says so, and every item carries its citation for the agent to check.
- **Unclassified items vanish from filtered calls.** `list_topics` reports how many are unclassified in the window, so a digest can say so.
- **Keyword index memory grows slightly** (a small frozenset per chunk). Negligible at a few hundred chunks.

## Migration Plan

No migration. After merge: restart the Claude Code session so `.mcp.json` picks up `topics`, and approve the new server.

## Open Questions

None.

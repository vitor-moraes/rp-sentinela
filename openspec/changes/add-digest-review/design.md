# Design

## Context

The gateway (`sentinela.gateway.Gateway`) routes calls to three stdio MCP servers whose nine tools all read. The planner and executor agents call tools through it. There is no write path yet, no tool annotations, and no persisted graph state. News articles carry topic labels (`topics.topic_items`), with the label review still pending, which this change does not depend on for correctness: a digest summarizes whatever the labels return, and the reviewer sees the articles it cites.

## Goals / Non-Goals

**Goals:** a real write action that a person must approve, enforced in code; a readability score from 0 to 5 built from objective criteria; a review that can happen long after the run started; tool annotations on every server.

**Non-Goals:** sending digests outside the database, scheduling, digests of gazette acts, approval inside the planner and executor agents, a web review screen.

## Decisions

### The gate lives in the gateway

Every call already passes through `Gateway.call`, so that is where the rule is enforced: a tool that is not read-only needs an approval. An approval is minted by `Gateway.issue_approval(name, arguments, reviewer)` and stored in the gateway with a hash of the tool name and canonical JSON arguments and a random nonce. `call(..., approval=...)` checks the hash and consumes the nonce. Only the review step calls `issue_approval`, after reading a human decision. Neither model has a path to it: the writer returns text, and the agents only see read-only tools.

The alternative, a flag checked inside the topics server, would trust whatever reached the server. Keeping the check before the server means a refused call never touches the database, and any future caller gets the same rule.

### Annotations

Every tool declares `ToolAnnotations(readOnlyHint=..., destructiveHint=...)` through the MCP SDK. The catalog records `read_only` and `destructive` per tool. A tool without annotations is treated as not read-only: forgetting to annotate a new tool fails closed.

### Digest tools on the topics server

A digest is a summary of one topic, so its tools live on the `topics` server and the platform keeps three servers. The server's existing tools and the two digest reads keep the read-only connection (`connect_read_only`); `publish_digest` and `unpublish_digest` open a writable connection (`db.connect`) for their one statement and close it. A separate server would isolate the writable connection in its own process, which is stronger, but the gate in the gateway already stops unapproved writes before any server sees them. Tools:

| Tool | readOnlyHint | destructiveHint |
|---|---|---|
| `list_digests` | true | false |
| `get_digest` | true | false |
| `publish_digest` | false | false |
| `unpublish_digest` | false | true |

`publish_digest` checks the topic key, the window (31 days at most) and that the text has citations. `unpublish_digest` keeps the row and changes its status, so nothing is lost.

### The workflow graph

A LangGraph `StateGraph` separate from the agents, because the steps are fixed:

```
gather → write → score → review ─┬─ approve → publish → END
   │                     ▲       └─ refuse (1st) → rewrite → score → review
   └─ no articles → END  │       └─ refuse (2nd) → END (refused)
                         └───────────────┘
```

- **gather:** `topics.topic_items` for the topic and window through the gateway, then `news.get_article` for up to 15 articles, each cut to 2,000 characters. Through the gateway so it is guarded and traced like any other call.
- **write / rewrite:** one model call (`DIGEST_MODEL`, Haiku by default). Articles reach it inside `<untrusted>` blocks numbered by article id. The rewrite also gets the refused text and the reviewer's reason.
- **score:** the three code criteria, then one judge call (`JUDGE_MODEL`) for the two judge criteria.
- **review:** `interrupt()` with the summary, the score, the failed criteria with reasons, and the cited articles' titles. Resumed with `Command(resume={"decision": "approve" | "refuse", "reason": ...})`.
- **publish:** `issue_approval` then `topics.publish_digest` with the approval.

### Readability criteria

| Key | Measured by | Pass when |
|---|---|---|
| `short_sentences` | code | average ≤ 25 words per sentence and no sentence > 40 |
| `length` | code | 80 to 300 words |
| `citations` | code | every paragraph or item has a `[article N]` and every N is in the material |
| `opening` | judge | the first sentence states the main point of the period |
| `plain_language` | judge | acronyms explained on first use, no unexplained jargon, no opinion or editorial adjectives |

Score = criteria met. Sentences are split on `.`, `!` or `?` followed by whitespace and a capital letter or a line break, so `R$ 1.200,00` and `n°` do not split. Words are runs of letters or digits; citation markers are not counted. The judge answers per criterion with `pass` and a reason, through function calling, with the summary inside `<material>`.

Three criteria measured by code keep most of the score stable between runs. The judge only decides what code cannot.

### Review threshold

Every digest is reviewed. A score of 4 or more shows the summary and asks for confirmation; below 4, the failed criteria and their reasons are shown first and the reviewer must type `aprovar` or `recusar`, not just press Enter.

### Persistence

- `AsyncPostgresSaver` from `langgraph-checkpoint-postgres`, on the same database, keyed by `thread_id = digest:<run_id>`. It creates its own tables with `setup()` on first use; they are left out of Alembic, as the library manages them.
- Migration `0007` adds `digests` (the published rows) and `digest_runs` (run id, topic, window, status, score, failed criteria, rewrites, timestamps). The workflow updates `digest_runs` as it moves; this is the run's own bookkeeping, not an action on the platform, so it is not gated. `make digest-review` reads pending runs from it.

Statuses: `running`, `awaiting_review`, `published`, `refused`, `empty`, `error`.

### Commands

- `make digest topic=<key> since=<date> until=<date>`: runs until the review and prints the run id, score and failed criteria.
- `make digest-review [id=<run> decision=approve|refuse reason="..."]`: with no arguments, lists pending runs and asks for each; with arguments, resumes one without prompts.
- `make digest-unpublish id=<digest> reason="..."`: asks for confirmation, then issues the approval and calls `unpublish_digest`.

### Tracing

One root span `sentinela.digest` per process segment (`digest.segment` = `start` or `resume`), with `digest.run_id`, `digest.topic`, `digest.since`, `digest.until`, `digest.articles`, `digest.score`, `digest.failed`, `digest.decision`, `digest.rewrites` and the total cost. Child spans `digest.gather`, `digest.write`, `digest.score`, `digest.review`, `digest.publish`, with the gateway's `gateway.call` spans and the model calls inside. The summary text is recorded only when content capture is on.

### Debugging notebook

`app/quality_checks/digest_debug.ipynb` walks through the whole flow one stage at a time, like `gateway_debug.ipynb` does for the gateway: the annotated catalog, the gate's refusals, gathering, writing, the readability score with its counts and the judge's raw reply, a run paused at review and resumed each way, the queue, and the traces. Each section runs on its own. Publishing is off by default; when turned on, the section unpublishes what it published, so debugging does not leave rows behind.

## Risks / Trade-offs

- **Rule-based sentence splitting is rough:** abbreviations and lists can miscount. The rules are tested on real summaries and the reasons show the counts, so a wrong fail is visible to the reviewer.
- **The judge criteria are still a model's opinion.** They are two out of five, each with a reason shown at review.
- **Topic labels are unreviewed.** A digest can include an article with a wrong label. The reviewer sees the cited titles; the label review stays a separate task.
- **The approval store is in memory.** An approval issued in one process cannot be used in another, which is intended: approvals are issued and used in the same resume.
- **Checkpointer tables outside Alembic.** Accepted to avoid copying the library's schema; documented in `docs/database.md`.

## Migration Plan

`make migrate` applies `0007`. The checkpointer creates its tables on the first `make digest`. Rollback: `make rollback` drops `digests` and `digest_runs`; the checkpointer tables can be dropped by hand and are listed in the docs.

## Open Questions

None blocking. The thresholds (25 and 40 words, 80 to 300 words) are starting values to revisit after the first real digests.

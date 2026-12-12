# Proposal

## Why

Every tool on the platform only reads. The next deliverables need write and destructive actions that a person must approve before they run, enforced in code rather than left to the model. The first real write the project needs is publishing a daily summary of a topic's news. A summary that is hard to read, or that cites articles it should not, must not reach readers unseen.

This change adds a topic digest workflow: a model writes the summary, a judge scores its readability from 0 to 5 against fixed criteria, and a person approves or refuses every summary before it is published. The score sets how much attention the review needs. Below 4, the person sees which criteria failed and must decide explicitly.

## What Changes

- **Tool annotations:** every MCP tool declares `readOnlyHint` and `destructiveHint` in `tools/list`. The nine current tools are read-only.
- **Digest tools on the existing `topics` server**, which keeps the platform at three servers: `list_digests` and `get_digest` (read-only), `publish_digest` (write) and `unpublish_digest` (destructive). The server's reads stay on a read-only connection; only the two write tools use a writable one.
- **An approval gate in the gateway:** a call to any tool that is not read-only is refused unless it carries an approval issued by the review step for that exact tool and arguments. A tool without annotations counts as not read-only.
- **The planner and executor agents keep a read-only catalog:** tools that are not read-only are left out of what they can plan and call.
- **A digest workflow in LangGraph:** gather a topic's articles in a window, write the summary, score it, pause for review, publish on approval. On refusal, the reason goes back to the writer for one rewrite, which is scored and reviewed again. A second refusal discards it.
- **A readability score from 0 to 5:** five pass-or-fail criteria, three measured by code (sentence length, total length, citations) and two by a judge (an opening that states the main point; plain, neutral language). The score is the number of criteria met.
- **A review queue:** the paused run is kept in a Postgres checkpointer. `make digest topic=... since=... until=...` starts a run and stops at the review; `make digest-review` lists pending digests and resumes each with approve or refuse (with a reason). It works without anyone at the terminal when the run starts, so a daily job can use it later.
- **A debugging notebook** (`app/quality_checks/digest_debug.ipynb`) that runs each stage on its own: the gate, gathering, writing, the score, pausing and resuming, the queue and the traces.
- **Tracing:** one trace per workflow segment (start, and each resume), linked by the run id, with the score, the failed criteria, the decision and the rewrites as attributes.

## Capabilities

### New Capabilities

- `topic-digests`: the digest workflow, the readability criteria and score, the review queue and the approval rules.

### Modified Capabilities

- `topics-mcp`: the four digest tools, their annotations, and a writable connection used only by the write tools.
- `mcp-gateway`: tools carry their annotations in the catalog; calls to tools that are not read-only need an approval.
- `agents`: the planner and executor see only read-only tools.

## Guardrails touched

- **Approval in code:** the gateway checks the approval, so neither the writer model nor the agents can publish by asking.
- **Untrusted text:** articles reach the writer and the judge inside `<untrusted>` and `<material>` blocks, as in the agents.
- **Secrets:** the writable connection is opened only by the topics server's two write tools, with the same `.env` handling as before. Nothing about it reaches a model.

## Out of scope

- Sending digests anywhere outside the database (email, messaging). Publishing means a row with status `published`.
- The daily schedule itself. This change makes it possible; scheduling comes later.
- Digests of gazette acts. This change summarizes news only.
- Approval for the planner and executor agents. They stay read-only here; a general approval node for them comes with the ReAct change.
- A web interface for review.

## Impact

- New dependency: `langgraph-checkpoint-postgres` (and `psycopg-pool`).
- New migration `0007`: tables `digests` and `digest_runs`. The checkpointer creates its own tables on first use.
- New code: digest tools in `sentinela/mcp_servers/topics.py`, `sentinela/digests/` (queries, criteria, judge, workflow, review command), gateway changes, annotations on the existing servers.
- New commands: `make digest`, `make digest-review`, `make digest-unpublish`. No new server: `.mcp.json` stays with gazette, news and topics.
- Cost: one writer call and one judge call per digest, two of each with a rewrite. With Haiku, a few tenths of a cent per digest.

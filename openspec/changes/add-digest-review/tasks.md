## 1. Annotations and the approval gate

- [x] 1.1 Declare `readOnlyHint: true` and `destructiveHint: false` on the nine gazette, news and topics tools; a stdio test that lists them with their annotations
- [x] 1.2 The gateway catalog records `read_only` and `destructive` per tool, treating a tool without annotations as not read-only; tests
- [x] 1.3 `Gateway.issue_approval` and `call(..., approval=)`: refuse tools that are not read-only without an approval, check tool and exact arguments, use once; tests (no approval, other arguments, reuse, server untouched)
- [x] 1.4 The planner and executor get only read-only tools; a test with a write tool in the catalog

## 2. Storage and the digest tools

- [x] 2.1 Add `langgraph-checkpoint-postgres`; migration `0007` with `digests` and `digest_runs`; up, down and up on the local database
- [x] 2.2 Digest queries (publish, unpublish, list, get) with topic, window and citation checks; tests against the database (skipped without one)
- [x] 2.3 The four digest tools on `sentinela.mcp_servers.topics` with their annotations, reads on the read-only connection and the two writes on a writable one; server and stdio tests

## 3. Readability score

- [x] 3.1 Sentence and word counting and the `short_sentences`, `length` and `citations` criteria; tests including `R$ 1.200,00`, `n°`, lists and an unknown citation
- [x] 3.2 The judge for `opening` and `plain_language` with `<material>` delimiters and function calling; an unreadable reply fails both with a reason; tests with a fake judge
- [x] 3.3 The score and failed criteria from the five results; tests

## 4. Workflow

- [x] 4.1 Gather through the gateway (`topics.topic_items`, then `news.get_article` for up to 15 articles cut to 2,000 characters); `empty` when there are none; tests with fake servers
- [x] 4.2 Writer and rewrite prompts (English, `[article N]` citations, untrusted blocks, the refusal reason in the rewrite); `DIGEST_MODEL` setting
- [x] 4.3 The graph with `interrupt` at review: approve publishes with an approval, first refusal rewrites, second refusal ends as `refused`; `digest_runs` kept up to date; tests with fake models and an in-memory checkpointer
- [x] 4.4 The Postgres checkpointer, and a test that pauses in one graph instance and resumes in another (skipped without a database)

## 5. Commands and tracing

- [x] 5.1 `make digest topic= since= until=`, printing the run id, score and failed criteria
- [x] 5.2 `make digest-review` interactive (low scores need `aprovar` or `recusar` typed) and with `id=`, `decision=`, `reason=`; a refusal without a reason is rejected; tests
- [x] 5.3 `make digest-unpublish id= reason=` with confirmation and an approval; tests
- [x] 5.4 The `sentinela.digest` trace per segment with its spans and attributes; a telemetry test

## 6. Docs

- [x] 6.1 `docs/agents/digests.md` (the workflow, the criteria and score, the review, approvals, commands, limits); `docs/mcp/topics.md` (the digest tools); README, `docs/commands.md`, `docs/observability.md`, `docs/database.md` and `docs/mcp/gateway.md` updated

## 7. Debugging notebook

- [x] 7.1 `app/quality_checks/digest_debug.ipynb`, in the style of `gateway_debug.ipynb`, each section runnable on its own against the real servers: (1) the catalog with each tool's annotations; (2) the gate: a write without approval, an approval for other arguments and a reused approval, all refused; (3) gathering a topic and window, with the articles and what was cut; (4) the writer's summary and the rewrite with a reason; (5) the readability score on any pasted text, with sentence and word counts, each criterion's reason and the judge's raw reply; (6) a full run paused at review, its saved state, and resuming it with approve, refuse then approve, or refuse twice; (7) the pending queue in `digest_runs`; (8) the run's traces from Tempo by `digest.run_id`. Publishing in the notebook is off by default (`PUBLISH = False`); when on, the digest is unpublished at the end of the section so the database is left as it was
- [ ] 7.2 Run every cell end to end on the real data and fix what fails

## 9. Title, subtitle and period

- [x] 9.1 Migration `0008` adds `title` and `subtitle` to `digests`; the writer returns a title, a subtitle and a body; `publish_digest` requires both
- [x] 9.2 The review shows the title, subtitle and period before the text
- [x] 9.3 The digest guide, the commands and the MCP tool docs describe the header; the notebook gate call passes the new fields
- [x] 9.4 The judge is called once per digest; an unreadable reply fails both judge criteria with the reason

## 8. Check on real data

- [ ] 8.1 `make test` passes
- [ ] 8.2 A digest for one topic and window, reviewed and approved; the row is published
- [ ] 8.3 A digest refused with a reason, the rewrite reviewed and approved
- [ ] 8.4 A direct call to `topics.publish_digest` without approval is refused and nothing is stored
- [ ] 8.5 The traces of a start and a resume in Tempo, linked by `digest.run_id`

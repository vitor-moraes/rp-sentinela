# Topic digests

A digest is a short summary of one topic over a window of news (at most 31 days). A model writes it, a readability score checks it, and a person approves or refuses it before anything is published. Nothing is published without that approval.

## The flow

1. **Gather.** The news articles labeled with the topic in the window (up to 15, each read in full through `news.get_article`). No articles ends the run as `empty`, with no model called.
2. **Write.** A model writes a title (at most 12 words), a subtitle (the topic and the period, at most 20 words) and 80 to 300 words of body, in English, citing each paragraph as `[article N]`. Each article reaches the model in its own `<untrusted>` block.
3. **Score.** Five criteria, one point each, so the score is 0 to 5. Three are measured by code and two by a judge model:

   | Criterion | Measured by | Passes when |
   |-----------|-------------|-------------|
   | `short_sentences` | code | average of 25 words or fewer per sentence, and no sentence over 40 |
   | `length` | code | 80 to 300 words |
   | `citations` | code | every paragraph cites an article, and every citation is an article in the material |
   | `opening` | judge | the first sentence states the main point of the period |
   | `plain_language` | code and judge | every acronym is explained where it first appears (code), and the judge finds no unexplained jargon or opinion |

   Code criteria are stable from one run to the next. The judge runs three times and each of its verdicts follows the majority, so one unusual answer does not decide a criterion. Each verdict carries a reason. A judge reply that cannot be read counts as a fail, with the reason recorded.
4. **Review.** The run pauses here. The reviewer sees the text, the score, each criterion with its reason, and the articles cited.
5. **Publish or rewrite.** An approval publishes the digest through the gateway, with an approval that only this decision can issue. A refusal needs a reason; the writer gets one rewrite with that reason, which is scored and reviewed again. A second refusal ends the run as `refused`.

## Reviewing

```
make digest topic=health since=2026-12-10 until=2026-12-11   # runs until the review pause
make digest-review                                            # lists pending runs and asks for each
make digest-review id=<run> decision=approve                  # one run, without prompts
make digest-review id=<run> decision=refuse reason="tom opinativo"
```

- **Score 4 or 5:** the reviewer answers `y` (publish) or `n` (refuse).
- **Score below 4:** the failed criteria and their reasons are shown first, and the reviewer must type `approve` or `refuse`. A bare `y` is not accepted.
- **Header:** the reviewer sees the title, the subtitle (topic and period) and the period in the top lines, before the text. The date of a digest is the period it covers, `since` to `until`.
- **Refusing** always asks for a reason. Without one, nothing is refused.

A run stays paused until someone reviews it, in any process: the state is kept in the database (LangGraph's Postgres checkpointer), so a daily job can start runs and a person can review them later with `make digest-review`.

## Unpublishing

```
make digest-unpublish id=<digest> reason="fonte errada"
```

It asks for the word `unpublish` before it runs, then takes the digest out of circulation. The row is kept with its status and reason, so nothing is lost.

## Where it lives

| Part | Where |
|------|-------|
| Graph (gather, write, score, review, publish) | `app/src/sentinela/digests/workflow.py` |
| Readability criteria and judge | `app/src/sentinela/digests/readability.py` |
| Storage rules (topics, windows, citations, scores) | `app/src/sentinela/digests/queries.py` |
| Gateway wiring, checkpointer, start and resume | `app/src/sentinela/digests/runner.py` |
| Commands | `app/src/sentinela/digests/cli.py` |
| Tools (`list_digests`, `get_digest`, `publish_digest`, `unpublish_digest`) | [mcp/topics.md](../mcp/topics.md) |

## Approvals

A write tool (`publish_digest`) or a destructive one (`unpublish_digest`) is refused by the gateway unless it carries an approval for that exact tool and those exact arguments. The approval is spent on use. The planner and the executor agents only see read-only tools, so an agent cannot publish, even by asking. See [mcp/gateway.md](../mcp/gateway.md#approvals).

## Tracing

Each step is its own trace, `sentinela.digest`, and they share a `digest.run_id`:

| Trace | When | Attributes |
|-------|------|-----------|
| `digest.segment=start` | `make digest` | topic, window, articles, score, failed criteria, status |
| `digest.segment=resume` | `make digest-review` | the decision, score, rewrites, the status after it, and the id of the published digest |
| `digest.segment=unpublish` | `make digest-unpublish` | the digest id and status |

The gateway's `gateway.call` spans and the model calls sit inside each trace.

## Limits

- **Two criteria are a model's judgment.** Each comes with a reason, and the reviewer can disagree.
- **The thresholds are starting values:** 25 and 40 words per sentence, 80 to 300 words, and at most 15 articles. Revisit them after the first real digests.
- **Topic labels are under review.** A digest can cite an article with a wrong label. The reviewer sees the cited titles and links.
- **Only news.** Digests of gazette acts are not part of this flow.
- **No schedule yet.** The workflow can run from a daily job; setting one up is a separate step.

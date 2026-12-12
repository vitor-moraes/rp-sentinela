## ADDED Requirements

### Requirement: Digest workflow
A digest run SHALL gather the news articles labeled with one topic in a window of at most 31 days, write a summary in Portuguese that cites articles as `[notícia N]`, score it, and pause for review before anything is published. A run with no articles SHALL end without writing or reviewing anything.

#### Scenario: A run pauses for review
- **WHEN** a digest is started for `health` over a window with articles
- **THEN** the run stops at review with the summary, its score and its failed criteria stored, and nothing is published

#### Scenario: No articles
- **WHEN** a digest is started for a window with no articles in the topic
- **THEN** the run ends with status `empty` and no model is called

### Requirement: Readability score
The summary SHALL be scored from 0 to 5 as the number of five readability criteria it meets, and each criterion SHALL record pass or fail with a reason.

#### Scenario: Score from criteria
- **WHEN** a summary meets every criterion except the opening
- **THEN** its score is 4 and its failed criteria list holds `opening`

### Requirement: Criteria measured by code
Three criteria SHALL be measured by code: `short_sentences` (an average of at most 25 words per sentence and no sentence over 40 words), `length` (between 80 and 300 words) and `citations` (every paragraph or list item cites at least one article, and every citation names an article in the material).

#### Scenario: Invalid citation
- **WHEN** a summary cites `[notícia 999]`, which is not in the material
- **THEN** the `citations` criterion fails and its reason names the id

#### Scenario: Long sentence
- **WHEN** one sentence has 45 words
- **THEN** the `short_sentences` criterion fails

### Requirement: Criteria measured by a judge
Two criteria SHALL be decided by a judge model: `opening` (the first sentence states the main point of the period) and `plain_language` (acronyms explained on first use, no unexplained jargon, no opinion or editorial adjectives). A judge reply that cannot be read SHALL count as a fail with the reason recorded.

#### Scenario: Unreadable judge reply
- **WHEN** the judge returns a reply that does not parse
- **THEN** both judge criteria fail with a reason saying the judge reply could not be read

### Requirement: Human review of every digest
Every digest SHALL be approved by a person before it is published. With a score of 4 or more, the review SHALL show the summary and the score and ask for confirmation; with a score below 4, it SHALL also show each failed criterion and its reason and require an explicit approve or refuse. Only the review step SHALL issue the approval the gateway checks.

#### Scenario: Approval publishes
- **WHEN** the reviewer approves a pending digest
- **THEN** `topics.publish_digest` is called once with that approval and the run ends with status `published`

#### Scenario: Low score is flagged
- **WHEN** a pending digest has a score of 2
- **THEN** the review shows the three failed criteria with their reasons before asking for a decision

### Requirement: Refusal and one rewrite
A refusal SHALL require a reason. After the first refusal, the writer SHALL rewrite the summary once with the reason, and the rewrite SHALL be scored and reviewed again. After a second refusal, the run SHALL end with status `refused` and nothing published.

#### Scenario: Refuse then approve
- **WHEN** the reviewer refuses with reason "muito longo" and then approves the rewrite
- **THEN** the writer received the reason, the rewrite was scored, and the rewrite is published

#### Scenario: Refuse twice
- **WHEN** the reviewer refuses the summary and then the rewrite
- **THEN** the run ends with status `refused` and `publish_digest` is never called

### Requirement: Review queue
Paused runs SHALL survive the end of the process. `make digest-review` SHALL list pending digests with topic, window, score and age, and SHALL resume a chosen one with a decision, interactively or with `id=` and `decision=` (and `reason=` for a refusal).

#### Scenario: Resume in another process
- **WHEN** a run pauses in one process and `make digest-review id=<id> decision=approve` runs later in another
- **THEN** the run resumes from its review and publishes

### Requirement: Digest tracing
Each start and each resume SHALL be one trace with `digest.run_id`, and the trace SHALL record the topic, the window, the number of articles, the score, the failed criteria, the decision and the number of rewrites, with spans for gathering, writing, judging, review and publishing.

#### Scenario: Trace of a resume
- **WHEN** a pending digest is approved
- **THEN** a trace with the same `digest.run_id` shows the review decision and the publish call

### Requirement: Digest header
Every digest SHALL have a title of at most 12 words and a subtitle of at most 20 words naming the topic and the period it covers. The period covered (`since` to `until`) is the digest's date. The reviewer SHALL see the title, subtitle and period before the text, and `publish_digest` SHALL refuse a digest without a title or subtitle.

#### Scenario: The writer returns a header
- **WHEN** the writer answers with a `TITLE:` line, a `SUBTITLE:` line, a blank line and the body
- **THEN** the title, the subtitle and the body are stored separately

#### Scenario: A digest without a title is not published
- **WHEN** `publish_digest` is called with an empty title
- **THEN** the call fails and nothing is stored

#### Scenario: The reviewer sees the header
- **WHEN** a run pauses for review
- **THEN** the review payload carries the title, the subtitle and the period

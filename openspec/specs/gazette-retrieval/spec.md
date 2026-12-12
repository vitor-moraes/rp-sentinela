# gazette-retrieval Specification

## Purpose

Defines how a question finds the acts that are sent to the answer model: the search over chunks, the grouping into acts, and the optional reranking that keeps only the best acts.

## Requirements

### Requirement: Retrieval without reranking is unchanged
When reranking is off, retrieval SHALL return the same acts in the same order as before this change for the same question, `k` and mode.

#### Scenario: Reranking off
- **WHEN** a question is asked with reranking off and `k=8`
- **THEN** the acts sent to the answer model are those of the hybrid search over 8 chunks, grouped by act in the order of each act's best chunk

### Requirement: Reranking keeps the best acts
When reranking is on, retrieval SHALL take a wider set of candidate chunks from the search, score each chunk against the question with the reranking model, group the chunks into acts ranked by their best chunk score, and send only the first `top_n` acts.

#### Scenario: Late act moves up
- **WHEN** reranking is on with `top_n=3` and the act that answers the question was in 5th place without reranking
- **THEN** that act is among the 3 acts sent if the reranking model scores one of its chunks above the chunks of the other acts

#### Scenario: Fewer acts than top_n
- **WHEN** the candidates cover only 2 acts and `top_n=3`
- **THEN** both acts are sent and nothing else is added

#### Scenario: No candidates
- **WHEN** the search returns no chunks
- **THEN** no acts are sent and the reranking model is not called

### Requirement: Sources keep their shape
Acts kept after reranking SHALL be sent in the same format as without reranking: a small act whole, a big act as its header, supplier list and matched chunks, with gaps marked.

#### Scenario: Big act after reranking
- **WHEN** a kept act is bigger than the whole-act limit
- **THEN** its source holds the act header and the candidate chunks of that act that were matched, in act order, with `[...]` where text is left out

### Requirement: Reranking is configurable
Reranking SHALL follow the `RERANK_ENABLED` setting, on by default with `top_n=3`, and the model, the number of candidate chunks and `top_n` SHALL be settable through settings and through the `ask` and `eval` commands, with the command values taking precedence for that run.

#### Scenario: Default settings
- **WHEN** a question is asked with no reranking setting or argument given
- **THEN** reranking is on, `cohere/rerank-5-fast` scores 30 candidate chunks, and at most 3 acts are sent

#### Scenario: Enabled for one evaluation run
- **WHEN** reranking is off in settings and `make eval rerank=1 top=3` is run
- **THEN** that run reranks and sends at most 3 acts per question, and its report records reranking on, the model, the candidate count and `top_n`

### Requirement: Reranking failure does not stop an answer
If the reranking model cannot be reached (no API key, network or provider error, incomplete response) on a question, retrieval SHALL fall back to the order without reranking, cut to `top_n` acts, and record the failure.

#### Scenario: Model unavailable
- **WHEN** reranking is on and the rerank call fails
- **THEN** the question is still answered from the search order cut to `top_n` acts, a warning is logged, and the rerank span is marked as an error

### Requirement: Reranking is traced
Each reranked retrieval SHALL record a span with the number of candidate chunks, the number of acts before and after the cut, the model name and the duration.

#### Scenario: One reranked question
- **WHEN** a question is answered with reranking on
- **THEN** its trace has a rerank span inside retrieval with candidates, acts before, acts kept, model and duration

### Requirement: Retrieval filters by topic
Retrieval SHALL accept an optional topic. With a topic, both the dense and the keyword candidates SHALL come only from acts labeled with that topic, before reranking. Acts with no classification SHALL not match any topic. Without a topic, retrieval SHALL behave as before.

#### Scenario: Topic filter before reranking
- **WHEN** a question is retrieved with topic `water-sanitation` and `top_n` 3
- **THEN** every returned act is labeled `water-sanitation`, and up to 3 acts are returned when at least 3 such acts match

#### Scenario: No topic
- **WHEN** a question is retrieved without a topic
- **THEN** the results are the same as before this change

# retrieval-evaluation Specification

## Purpose

Defines the ranking metrics the evaluation reports next to the RAG triad, so a change in retrieval can be judged on order and on length of the source list, not only on precision.

## Requirements

### Requirement: Ranking metrics without a judge
For answerable questions with an expected act, the evaluation SHALL report hit@1 (share of questions whose expected act is the first source), mean reciprocal rank (average of 1/rank, counting 0 when the act is not retrieved) and the average number of acts sent.

#### Scenario: Mixed ranks
- **WHEN** three answerable questions have their expected act at rank 1, rank 4 and not retrieved
- **THEN** hit@1 is 1/3, MRR is (1 + 0.25 + 0) / 3 = 0.417, and `expected_act_found` is 2/3

#### Scenario: Unanswerable questions
- **WHEN** a question is marked unanswerable
- **THEN** it does not count in hit@1 or MRR, but its acts count in the average number of acts sent

### Requirement: Reports record the retrieval configuration
Each evaluation report SHALL record whether reranking was on and, if so, the model, the candidate count and `top_n`, next to `k` and the mode.

#### Scenario: Comparing two runs
- **WHEN** two reports are produced, one with reranking off and one with `top_n=3`
- **THEN** each report's configuration says which setup produced it, so their summaries can be compared side by side

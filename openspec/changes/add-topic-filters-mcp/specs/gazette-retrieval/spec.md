# Spec Delta

## ADDED Requirements

### Requirement: Retrieval filters by topic
Retrieval SHALL accept an optional topic. With a topic, both the dense and the keyword candidates SHALL come only from acts labeled with that topic, before reranking. Acts with no classification SHALL not match any topic. Without a topic, retrieval SHALL behave as before.

#### Scenario: Topic filter before reranking
- **WHEN** a question is retrieved with topic `water-sanitation` and `top_n` 3
- **THEN** every returned act is labeled `water-sanitation`, and up to 3 acts are returned when at least 3 such acts match

#### Scenario: No topic
- **WHEN** a question is retrieved without a topic
- **THEN** the results are the same as before this change

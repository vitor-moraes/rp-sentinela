# news-ingestion Specification

## Purpose

News articles about Ribeirão Preto are stored once, cleaned and searchable, so the press view can sit beside the city-hall view. Topic labels for articles come in a later change.

## Requirements

### Requirement: Store each feed article once
The system SHALL read the ACidade ON feed and store each item keyed by its feed `guid`. An item whose `guid` is already stored SHALL be skipped.

#### Scenario: New articles
- **WHEN** the feed contains 50 items and 48 are already stored
- **THEN** the run stores 2 articles and reports 48 skipped

#### Scenario: Re-running the command
- **WHEN** the same feed is read twice
- **THEN** the second run stores nothing and changes no stored article

### Requirement: Clean article text
The system SHALL store the article body as plain text with HTML removed, and SHALL keep the title, URL, publication time and categories as published.

#### Scenario: HTML in the body
- **WHEN** an article body contains paragraphs, links and scripts
- **THEN** the stored text contains the paragraph text and no tags or script content

### Requirement: Mask personal IDs
The system SHALL mask CPF numbers in article text as `[CPF]` and SHALL keep CNPJ numbers.

#### Scenario: CPF in a story
- **WHEN** an article quotes a full CPF
- **THEN** the stored text contains `[CPF]` in its place and the CPF digits are not stored

#### Scenario: CNPJ in a story
- **WHEN** an article names a company with its CNPJ
- **THEN** the CNPJ is stored unchanged

### Requirement: Isolate failures per article
A failure on one article SHALL NOT stop the run or prevent other articles from being stored.

#### Scenario: One bad item
- **WHEN** one item has a malformed body
- **THEN** the other items are stored, and the run reports the failed `guid` and the reason

### Requirement: Search and cite news
The system SHALL chunk, embed and store article text so it can be searched, and every stored article SHALL keep its URL so answers can cite it.

#### Scenario: Search result
- **WHEN** a stored article is returned by search
- **THEN** the result includes the article title, publication time and URL

### Requirement: Trace news ingestion
The system SHALL record a root span `ingest.document` for each run with `sentinela.source="news"`, a child span for each article with `news.guid`, and counters for articles stored, skipped and failed.

#### Scenario: Run trace
- **WHEN** a news run finishes
- **THEN** its trace shows the feed fetch, each article, and the stored, skipped and failed counts

## ADDED Requirements

### Requirement: Coverage in the server instructions

The news server SHALL add one line to its MCP instructions, `Coverage: news articles published from <first date> to <last date>.`, read from the database when the server starts. When there are no articles, the line SHALL say so.

#### Scenario: Articles from 10 to 12 December
- **WHEN** the news server starts and the articles were published between 2026-12-10 and 2026-12-12
- **THEN** its instructions contain `Coverage: news articles published from 2026-12-10 to 2026-12-12.`

## ADDED Requirements

### Requirement: Coverage in the server instructions

The gazette server SHALL add one line to its MCP instructions, `Coverage: Official Gazette editions published from <first date> to <last date>.`, read from the database when the server starts. When there are no editions, the line SHALL say so.

#### Scenario: Editions from 9 to 13 November
- **WHEN** the gazette server starts and the editions were published between 2026-11-09 and 2026-11-13
- **THEN** its instructions contain `Coverage: Official Gazette editions published from 2026-11-09 to 2026-11-13.`

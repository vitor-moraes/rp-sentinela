# gazette-mcp Specification

## Purpose

A read-only MCP server over the Diário Oficial data, so agents and MCP clients can search acts, read them, list them by date and query tender awards, with every result citable.

## Requirements

### Requirement: Local stdio server
The `gazette` MCP server SHALL run as a local process speaking MCP over stdio, and SHALL write nothing but protocol messages to stdout.

#### Scenario: Client starts the server
- **WHEN** an MCP client starts the server with the command in `.mcp.json` and lists its tools
- **THEN** it gets `search_acts`, `get_act`, `list_acts` and `query_awards`, each with a description and an input schema

#### Scenario: Logs while serving
- **WHEN** the server logs a warning while handling a call
- **THEN** the log goes to stderr or telemetry, and stdout still carries only protocol messages

### Requirement: Read-only access
The server SHALL open its database session read-only and SHALL expose no tool that writes data.

#### Scenario: A write reaches the session
- **WHEN** any statement that changes data is attempted on the server's connection
- **THEN** the database rejects it and nothing changes

### Requirement: Results are citable
Every act returned by any tool SHALL include its act id, title, act type, department, edition number, publication date and first page, and a citation string built from them.

#### Scenario: Citation on a search result
- **WHEN** `search_acts` returns an act
- **THEN** the act has a citation such as `PORTARIA Nº 1763 — DO 12.518 de 2026-11-10, p. 2`

### Requirement: Search acts
`search_acts` SHALL take a question and optional `act_type`, `since` and `until`, run the configured retrieval (hybrid search with reranking when enabled), and return the acts in rank order with their source text, whether the text is the whole act, and the citation fields.

#### Scenario: Question with a CNPJ
- **WHEN** `search_acts` is called with `Qual empresa tem o CNPJ 41.992.588/0001-94?`
- **THEN** the first act is the EDITAL DE ADJUDICAÇÃO of 2026-11-10 that lists that CNPJ

#### Scenario: Date filter
- **WHEN** `search_acts` is called with `since=2026-11-12` and `until=2026-11-12`
- **THEN** every returned act was published on 2026-11-12

#### Scenario: Nothing found
- **WHEN** no act matches
- **THEN** the result is an empty list, not an error

### Requirement: Get an act
`get_act` SHALL return one act's full text and citation fields by act id, capped at a maximum length with a flag saying whether the text was cut.

#### Scenario: Existing act
- **WHEN** `get_act` is called with the id of a stored act
- **THEN** it returns the act's full masked text, its citation fields and `truncated=false` when the text fits the cap

#### Scenario: Unknown act
- **WHEN** `get_act` is called with an id that does not exist
- **THEN** the call returns a tool error saying the act was not found

### Requirement: List acts
`list_acts` SHALL return acts published in a date range, optionally filtered by act type and by department (case-insensitive substring), ordered by publication date and position in the edition, with citation fields and no text, paginated by `limit` (default 50, at most 200) and `offset`, and with the total count.

#### Scenario: One day's acts
- **WHEN** `list_acts` is called with `since=2026-11-10` and `until=2026-11-10`
- **THEN** it returns the 45 acts of edition 12.518 in edition order, and `total` is 45

#### Scenario: Range too wide
- **WHEN** `list_acts` is called with a range longer than 31 days
- **THEN** the call returns a tool error asking for a shorter range

### Requirement: Query awards
`query_awards` SHALL filter award records by CNPJ (any punctuation), supplier name (case-insensitive substring), buyer (case-insensitive substring), tender number and publication date range, and either list the records with their act citation or, with `group_by` set to `supplier`, `buyer` or `tender`, return one row per group with the summed declared totals, the record count and the act ids behind each sum.

#### Scenario: Records by CNPJ
- **WHEN** `query_awards` is called with `cnpj=41.992.588/0001-94`
- **THEN** it returns the award of O CAMINHO RP COMERCIO ATACADISTA DE MERCADORIAS LTDA in pregão 0127/2026 with total 551097.00 and the citation of its act

#### Scenario: Totals by supplier
- **WHEN** `query_awards` is called with `group_by=supplier` for the week 2026-11-09 to 2026-11-13
- **THEN** each row has the supplier, its CNPJ, the sum of its declared totals, the number of awards and the ids of the acts summed

#### Scenario: Price registration is visible
- **WHEN** a returned award or group includes price registration awards
- **THEN** the result says so, and the tool description states that price registration totals are maximums, not payments

### Requirement: Bad input is a tool error
Invalid arguments (unknown `act_type` format, `since` after `until`, unknown `group_by`, limits out of range) SHALL return a tool error with a message the client can act on, and SHALL not stop the server.

#### Scenario: Dates in the wrong order
- **WHEN** a tool is called with `since=2026-11-13` and `until=2026-11-09`
- **THEN** the call returns a tool error saying `since` must not be after `until`, and the next call works

### Requirement: Tool calls are traced
Each tool call SHALL produce a root span `mcp.tool <name>` with the arguments, the number of results and the duration, and an error status when the call fails.

#### Scenario: A search call
- **WHEN** `search_acts` is called
- **THEN** a trace `mcp.tool search_acts` holds the retrieval spans as children and records how many acts were returned

### Requirement: Filter acts by topic
`search_acts` and `list_acts` SHALL accept an optional `topic`, one of the six topic keys. With a topic, only acts labeled with it SHALL be returned, and `list_acts`' `total` SHALL count only those. An unknown key SHALL be a tool error that lists the valid keys.

#### Scenario: Listing a topic
- **WHEN** `list_acts` is called for a week with topic `health`
- **THEN** every act returned is labeled `health`, and `total` counts only health acts in that week

#### Scenario: Unknown topic
- **WHEN** `search_acts` is called with topic `crime`
- **THEN** the call fails with an error naming the six valid keys

### Requirement: Act references carry topics
Every act reference returned by the gazette server SHALL include `topics`: the stored list (possibly empty), or null for an act that is not classified.

#### Scenario: Reference of a labeled act
- **WHEN** `get_act` returns an act labeled `procurement-contracts` and `education`
- **THEN** its reference has `topics` with both keys

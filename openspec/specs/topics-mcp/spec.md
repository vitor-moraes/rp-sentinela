# topics-mcp Specification

## Purpose

A read-only MCP server that answers "what is there about this topic", across the gazette and the news, for the Q&A agent and the daily digest.

## Requirements

### Requirement: Local read-only stdio server
The system SHALL provide an MCP server named `topics`, started with `make mcp-topics` and listed in `.mcp.json`, that reads the database through a read-only session and offers only the tools below.

#### Scenario: Write attempt
- **WHEN** any code path of the server tries to write to the database
- **THEN** the database rejects it, because the session is read-only

### Requirement: List topics
`list_topics` SHALL return the six topics with key, label and description. With an optional window (`since`, `until`, at most 31 days), it SHALL also return, per topic, how many acts and how many articles in the window carry it, and how many acts and articles in the window are not classified.

#### Scenario: Counts for a week
- **WHEN** `list_topics` is called for 2026-11-09 to 2026-11-13
- **THEN** each topic has an act count and an article count for that window, and the unclassified counts are reported separately

#### Scenario: No window
- **WHEN** `list_topics` is called without dates
- **THEN** it returns the six topics without counts

### Requirement: Items of a topic
`topic_items` SHALL take a topic key and a window (`since` and `until`, required, at most 31 days) and return two separate lists, acts and articles, labeled with that topic in the window, newest first. Each list SHALL be paginated on its own (`limit` 1 to 50, default 20, and `offset`) and SHALL report its total. Each item SHALL carry its citation and its topics.

#### Scenario: A day of one topic
- **WHEN** `topic_items` is called for `water-sanitation` on one day
- **THEN** it returns the acts and the articles of that day labeled `water-sanitation`, in separate lists, each with a citation and a total

#### Scenario: Window too long
- **WHEN** `topic_items` is called with a 40-day window
- **THEN** the call fails with an error saying the limit is 31 days

### Requirement: Dates per source
Act dates SHALL be the edition's publication date. Article dates SHALL be the local day in America/Sao_Paulo, as in the news server.

#### Scenario: Late-night article
- **WHEN** an article was published at 22:30 local time on 2026-12-11
- **THEN** it belongs to 2026-12-11 in `topic_items` and `list_topics`

### Requirement: Topics are presented as labels
The server's instructions and tool descriptions SHALL say that topics come from an automatic classifier, that acts are official publications and articles are press coverage, and that any statement in an answer must rest on the cited text, not on the label.

#### Scenario: Instructions
- **WHEN** a client reads the server's instructions
- **THEN** they state that topics are automatic labels and that acts and articles are different kinds of source

### Requirement: Bad input and tracing
Bad input (unknown topic, bad date, window too long, limit out of range) SHALL be a tool error with a message naming the problem. Each call SHALL be traced as `mcp.tool <name>` with `mcp.server=topics` and the number of items returned.

#### Scenario: Traced call
- **WHEN** `topic_items` returns 3 acts and 2 articles
- **THEN** a trace `mcp.tool topic_items` exists with `mcp.server=topics` and a result count of 5

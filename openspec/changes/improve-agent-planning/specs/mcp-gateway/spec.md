## ADDED Requirements

### Requirement: Coverage per server in the catalog

When it opens a session, the gateway SHALL keep the `Coverage:` line of the server's instructions, if there is one, and the catalog SHALL expose it per server. A server without that line SHALL have no coverage. The rest of the instructions SHALL NOT be passed on.

#### Scenario: A server states its coverage
- **WHEN** the news server's instructions contain a `Coverage:` line
- **THEN** the catalog's coverage for `news` is that line

#### Scenario: A server without coverage
- **WHEN** the topics server's instructions have no `Coverage:` line
- **THEN** the catalog has no coverage for `topics`

## ADDED Requirements

### Requirement: Tool annotations in the catalog
Every tool on every server SHALL declare `readOnlyHint` and `destructiveHint`, and the gateway catalog SHALL record, for each tool, whether it is read-only and whether it is destructive. A tool that declares no annotations SHALL be recorded as not read-only.

#### Scenario: Current tools are read-only
- **WHEN** the gateway opens the gazette, news and topics servers
- **THEN** all nine of their tools are recorded as read-only

#### Scenario: Missing annotations
- **WHEN** a server lists a tool without annotations
- **THEN** the catalog records it as not read-only

### Requirement: Approval gate for writes
The gateway SHALL refuse, with status `invalid` and without contacting the server, any call to a tool that is not read-only unless the call carries an approval for that tool and those exact arguments. An approval SHALL be usable once.

#### Scenario: Write without approval
- **WHEN** `topics.publish_digest` is called with no approval
- **THEN** the outcome is `invalid` with a message saying the tool needs approval, and the server receives nothing

#### Scenario: Approval for other arguments
- **WHEN** an approval issued for one text is used to publish a different text
- **THEN** the call is refused

#### Scenario: Approval used twice
- **WHEN** the same approval is used for a second call
- **THEN** the second call is refused

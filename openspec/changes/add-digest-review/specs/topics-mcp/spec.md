## ADDED Requirements

### Requirement: Digest tools and annotations
The `topics` MCP server SHALL expose, next to `list_topics` and `topic_items`, `list_digests` and `get_digest` with `readOnlyHint: true`, `publish_digest` with `readOnlyHint: false` and `destructiveHint: false`, and `unpublish_digest` with `readOnlyHint: false` and `destructiveHint: true`, in its `tools/list` response.

#### Scenario: Annotations are listed
- **WHEN** a client lists the topics server's tools
- **THEN** the four digest tools carry the annotations above, and `list_topics` and `topic_items` are read-only

### Requirement: Publishing a digest
`publish_digest` SHALL store a digest with its topic, window, title, subtitle, text, cited article ids, readability score, failed criteria and the reviewer's decision, with status `published`, and SHALL return the new digest id. It SHALL refuse a text with no citations, a topic that is not a known key, or a window longer than 31 days.

#### Scenario: A digest is published
- **WHEN** `publish_digest` is called with a valid topic, window, text and citations
- **THEN** a row with status `published` exists and its id is returned

#### Scenario: Unknown topic
- **WHEN** `publish_digest` is called with topic `saude`
- **THEN** the call fails with an error listing the valid topic keys and nothing is stored

### Requirement: Unpublishing a digest
`unpublish_digest` SHALL set a published digest's status to `unpublished` with the reason given, and SHALL fail for an id that does not exist or is not published.

#### Scenario: A digest is unpublished
- **WHEN** `unpublish_digest` is called on a published digest with a reason
- **THEN** its status is `unpublished` and the reason is stored

### Requirement: Reading digests
`list_digests` SHALL list digests by topic, status and window, newest first, with a limit of at most 50; `get_digest` SHALL return one digest with its full text.

#### Scenario: Listing published digests
- **WHEN** `list_digests` is called with status `published`
- **THEN** only published digests are returned, newest first

### Requirement: Writable connection only for writes
The topics server SHALL keep serving its read-only tools on a read-only database connection, and SHALL open a writable connection only to run `publish_digest` and `unpublish_digest`.

#### Scenario: Reads stay read-only
- **WHEN** `topic_items` or `list_digests` runs
- **THEN** it uses the read-only connection

## ADDED Requirements

### Requirement: Agents see only read-only tools
The planner and executor SHALL be offered only tools recorded as read-only in the gateway catalog. A plan step naming a tool that is not read-only SHALL be refused as an unknown tool.

#### Scenario: Publish is not offered
- **WHEN** the topics server offers the digest tools and the planner receives the catalog
- **THEN** `topics.publish_digest` and `topics.unpublish_digest` are not in it, and `topics.list_digests` is

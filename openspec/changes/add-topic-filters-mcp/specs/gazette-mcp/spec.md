# Spec Delta

## ADDED Requirements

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

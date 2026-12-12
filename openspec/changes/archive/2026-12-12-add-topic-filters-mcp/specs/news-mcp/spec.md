# Spec Delta

## ADDED Requirements

### Requirement: Filter articles by topic
`search_news` and `list_news` SHALL accept an optional `topic`, one of the six topic keys. With a topic, only articles labeled with it SHALL be returned, and `list_news`' `total` SHALL count only those. An unknown key SHALL be a tool error that lists the valid keys.

#### Scenario: Searching a topic
- **WHEN** `search_news` is called with "falta de água" and topic `water-sanitation`
- **THEN** every article returned is labeled `water-sanitation`

### Requirement: Article references carry topics
Every article reference returned by the news server SHALL include `topics`: the stored list (possibly empty), or null for an article that is not classified.

#### Scenario: Reference of an article with no topic
- **WHEN** `get_article` returns a lottery article labeled with no topic
- **THEN** its reference has `topics` equal to an empty list

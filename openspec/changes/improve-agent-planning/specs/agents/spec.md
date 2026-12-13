## ADDED Requirements

### Requirement: Coverage in the planner input

The planner SHALL receive the coverage line of each available server, under the tool list, so it can choose date windows that the data covers.

#### Scenario: The planner sees both coverages
- **WHEN** the gazette and news servers state their coverage
- **THEN** the planner input lists both lines

### Requirement: Date windows for news

The planner SHALL use a date window for news only when the question gives one for the news. For "recent" news without a window, it SHALL use the latest days the news covers, or no window. It SHALL NOT reuse a window that the question gives for the acts.

#### Scenario: Acts in a window and recent news
- **WHEN** the question asks for acts between 2026-11-09 and 2026-11-13 and for recent news
- **THEN** the news step has no window, or a window inside the news coverage, and never 2026-11-09 to 2026-11-13

### Requirement: Empty results state their period

When a search or list returns nothing, the executor SHALL say which period was searched and, if the coverage is known, the period the source covers, instead of saying that the information does not exist.

#### Scenario: No news in the window searched
- **WHEN** a news search between 2026-11-09 and 2026-11-13 returns nothing and the news covers 2026-12-10 to 2026-12-12
- **THEN** the answer says there are no news in 2026-11-09 to 2026-11-13 and that the news available covers 2026-12-10 to 2026-12-12

### Requirement: No recounting

When a result already gives a count or a total, the executor SHALL NOT page through a list to count again.

#### Scenario: A count from the topics server
- **WHEN** `topics.list_topics` returns the number of procurement acts in the window
- **THEN** the executor uses that number and does not page `gazette.list_acts` to count them

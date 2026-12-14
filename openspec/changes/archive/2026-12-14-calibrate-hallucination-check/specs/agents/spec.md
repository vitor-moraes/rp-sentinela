## ADDED Requirements

### Requirement: Long list results are cut between items

When a tool result is longer than the executor's limit and holds a list, the executor SHALL receive only whole items, in order, followed by a note that says how many items are shown, how many the result holds, and, when the tool takes an `offset`, the offset that reads the rest. A result without a list SHALL be cut at the limit with a note, as before.

#### Scenario: Fifty acts that do not fit
- **WHEN** `gazette.list_acts` returns 50 of 52 acts and the 50 do not fit in the limit
- **THEN** the executor sees the first acts that fit, each whole, and a note such as "showing 38 of 52 acts; call again with offset=38 for the rest"

#### Scenario: A result that fits
- **WHEN** a result is shorter than the limit
- **THEN** the executor sees it whole and no note is added

### Requirement: Citable ids come from what was shown

The ids an answer may cite SHALL be those in the part of each result that the executor was shown. An id that was only in the part that was cut SHALL count as an invalid citation.

#### Scenario: Citing an act that was cut
- **WHEN** the answer cites an act that was in the result but not in the items shown
- **THEN** that citation is listed as invalid

### Requirement: Answers list only what was seen

When a result shows only part of a list, the executor SHALL say how many items were shown and how many there are, and SHALL NOT describe items it did not see. When the question needs every item, it SHALL read the rest with `offset` before answering.

#### Scenario: A partial list in the answer
- **WHEN** the executor answers from a list that showed 38 of 52 acts and does not read the rest
- **THEN** the answer says it lists 38 of 52 acts

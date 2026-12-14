## MODIFIED Requirements

### Requirement: No-tools mode

The agents SHALL run without tools when asked: the planner SHALL be told that no tools are available and SHALL be allowed a plan with no steps, and the executor SHALL be offered no tools and answer from its own knowledge. No call SHALL reach the gateway, and neither the planner nor the executor SHALL receive any data from the servers, including their coverage lines.

#### Scenario: A question without tools
- **WHEN** a question runs with tools off
- **THEN** the answer has no tool calls, no servers used, and the gateway receives no call

#### Scenario: The executor tries to call a tool anyway
- **WHEN** the executor's reply in no-tools mode contains a tool call
- **THEN** the call is not run and the turn ends with the executor's text, or with no answer

#### Scenario: No coverage without tools
- **WHEN** a question runs with tools off and the servers state their coverage
- **THEN** neither the planner's nor the executor's input contains a `Coverage:` line

## ADDED Requirements

### Requirement: The judge reads results as the executor saw them

For a tool-enabled run, the accuracy judge SHALL see each tool result exactly as the executor saw it, with the same cut and the same note, so a fact the executor read is not counted as fabricated.

#### Scenario: A fact from the end of a long result
- **WHEN** the executor cites an act that appears after the first 8,000 characters of a result it was shown in full
- **THEN** the judge sees that act and does not list it as a hallucination

#### Scenario: An item the executor never saw
- **WHEN** the answer describes an act that was cut from the result shown to the executor
- **THEN** the judge does not see that act either, and lists it as a hallucination


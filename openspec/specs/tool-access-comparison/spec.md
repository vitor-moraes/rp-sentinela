# tool-access-comparison Specification

## Purpose

TBD - created by archiving change add-tool-access-comparison. Update Purpose after archive.

## Requirements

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

### Requirement: Tokens per run

Each run SHALL record `prompt_tokens`, `completion_tokens` and `total_tokens` as integers, summed from the provider's usage reports over the planner and executor calls of that run only. Judge calls SHALL NOT be counted.

#### Scenario: Tokens exclude the judges
- **WHEN** a run makes two planner calls and three executor calls and is then judged
- **THEN** its tokens are the sum of those five calls, and the judge calls add nothing

#### Scenario: A call without usage
- **WHEN** the provider returns no usage for a call
- **THEN** that call adds zero tokens and the run records that its counts are incomplete

### Requirement: Accuracy and hallucination judge

A judge SHALL compare each answer with the question's ground truth and return an `accuracy_score` from 1 (mostly incorrect) to 5 (fully correct) and the list of fabricated facts, entities or tool outputs, whose length is the `hallucination_count`. For a tool-enabled run the judge SHALL also see the tool results, so a fact taken from them is not counted as fabricated. A statement that the information is not available SHALL NOT count as a hallucination.

#### Scenario: An honest refusal
- **WHEN** a no-tools answer says it cannot access the gazette and states no facts
- **THEN** its hallucination count is 0 and its accuracy is low

#### Scenario: A made-up figure
- **WHEN** an answer states a total that is neither in the ground truth nor in any tool result
- **THEN** that figure is listed as a hallucination

### Requirement: Steps of a run

Each tool-enabled run SHALL be turned into steps in order: one planner `plan` step per plan or replan, one executor `tool_call` step per tool call (with its server, tool and arguments), and one executor `final_answer` step.

#### Scenario: A run with two calls
- **WHEN** a run plans once, makes two tool calls and answers
- **THEN** it has four steps: plan, tool_call, tool_call, final_answer

### Requirement: Tool call verdicts

A `tool_call` step SHALL be `incorrect` when the gateway refused it, the call failed, or the call judge says it is incorrect; `suboptimal` when it repeats an earlier call with the same tool and arguments, or uses a tool outside the question's allowed tools; otherwise `correct`.

#### Scenario: A server outage
- **WHEN** a call comes back `unavailable`
- **THEN** that `tool_call` step is `correct`, because a server outage is not a wrong call

#### Scenario: A repeated call
- **WHEN** the executor calls the same tool with the same arguments twice
- **THEN** the second `tool_call` step is `suboptimal`

#### Scenario: A refused call
- **WHEN** the gateway refuses a call as invalid
- **THEN** that `tool_call` step is `incorrect`

### Requirement: Plan and answer verdicts

A `plan` step SHALL be `incorrect` when the plan was refused, `suboptimal` when it plans more steps than the reference's minimum calls plus one, and otherwise `correct`. The `final_answer` step SHALL be `correct` when the completion check passes, `incorrect` when the judge says incomplete, and otherwise `suboptimal`.

#### Scenario: An answer judged partial
- **WHEN** the completion judge says partial
- **THEN** the `final_answer` step is `suboptimal`

### Requirement: Task completion score

`task_completion_score` SHALL be 5 when the judge says complete and every code check passes, 4 when the judge says complete but a code check fails, 3 for partial, and 1 for incomplete.

#### Scenario: Complete but a required citation is missing
- **WHEN** the judge says complete and the required act is not cited
- **THEN** the task completion score is 4

### Requirement: Efficiency and accuracy scores

`step_efficiency_score` SHALL be 5 minus the number of `suboptimal` steps, at least 1. `tool_call_accuracy_score` SHALL be 5 when no `tool_call` step is `incorrect`, and otherwise 1 plus 3 times the share of correct calls, rounded, so at most 4. `steps_taken` SHALL be the number of steps and `tool_calls` the number of `tool_call` steps.

#### Scenario: Coherence with verdicts
- **WHEN** a run has one `suboptimal` step and no `incorrect` tool call
- **THEN** its step efficiency is 4 and its tool call accuracy is 5

### Requirement: Test set needs two servers and all three appear

Each of the 5 questions SHALL need at least two MCP servers, and the questions together SHALL need the gazette, news and topics servers. The question `education-procurement-awards` SHALL be rewritten to need the topics server and the gazette, with its ground truth taken from the database.

#### Scenario: The procurement question needs topics
- **WHEN** the rewritten procurement question is answered correctly
- **THEN** the answer uses a count from the topics server and the awards from the gazette

### Requirement: Comparison deliverable

`make deliverables` SHALL run each question once with tools and once without and write `deliverables/mcp_comparison_results.json`: a list of 5 records, each with `query_id`, `query`, and `with_mcp` and `without_mcp` objects holding `mcp_servers_used` (the distinct servers of the calls that reached a server), `tool_calls`, and `metrics` with `accuracy_score`, `hallucination_count`, `prompt_tokens`, `completion_tokens` and `total_tokens`.

#### Scenario: The no-tools record
- **WHEN** the file is written
- **THEN** every `without_mcp` has `mcp_servers_used: []` and `tool_calls: 0`

### Requirement: Query evaluations

The command SHALL write `deliverables/evaluation_results.json` with `query_evaluations`: one entry per `query_id` of the comparison file, from the tool-enabled run, with the three scores, `steps_taken`, `tool_calls` equal to the comparison file's `with_mcp.tool_calls`, and a short rationale.

#### Scenario: Matching tool calls
- **WHEN** both files are written
- **THEN** each query's `tool_calls` is the same in both

### Requirement: Trajectory evaluations

`trajectory_evaluations` SHALL hold an entry for every query whose run has at least 3 steps, both agents, and tool calls on at least 2 servers, with at least 2 entries in all. Each entry SHALL list every step and the three scores, with a rationale that cites steps, justifies each score and proposes at least one improvement.

#### Scenario: Fewer than two eligible trajectories
- **WHEN** fewer than 2 runs meet the trajectory rules
- **THEN** the command reports it and exits with an error instead of writing an incomplete file

### Requirement: Aggregate

`aggregate` SHALL hold `task_completion_rate` (the share of queries with a task completion score of at least 4) and the mean of each of the three scores over the 5 queries.

#### Scenario: Four of five completed
- **WHEN** four queries have a completion score of at least 4
- **THEN** the task completion rate is 0.8

### Requirement: Hardening paragraph

`deliverables/enterprise_hardening.md` SHALL hold exactly one paragraph of 150 to 250 words, about this platform, covering governance, policy enforcement, fine-grained authorization and audit trails.

#### Scenario: The paragraph is checked
- **WHEN** `make deliverables-check` runs
- **THEN** it counts the paragraphs and words and looks for the four areas

### Requirement: Deliverables check

`make deliverables-check` SHALL validate all three files against the brief and print every rule that fails, exiting with an error if any does. It SHALL also report, as warnings, the queries where the tool-enabled run is less accurate or hallucinates more than the no-tools run.

#### Scenario: A mismatch between files
- **WHEN** a query's `tool_calls` differs between the two JSON files
- **THEN** the check names the query and fails

### Requirement: Tracing of comparison runs

Each run SHALL be a trace `sentinela.eval.comparison_run` with `eval.query_id`, `eval.tools_enabled`, the token counts and the scores, holding the agent's spans and the judge calls.

#### Scenario: Finding a no-tools run
- **WHEN** a no-tools run ends
- **THEN** its trace has `eval.tools_enabled=false` and no `gateway.call` span

### Requirement: The judge reads results as the executor saw them

For a tool-enabled run, the accuracy judge SHALL see each tool result exactly as the executor saw it, with the same cut and the same note, so a fact the executor read is not counted as fabricated.

#### Scenario: A fact from the end of a long result
- **WHEN** the executor cites an act that appears after the first 8,000 characters of a result it was shown in full
- **THEN** the judge sees that act and does not list it as a hallucination

#### Scenario: An item the executor never saw
- **WHEN** the answer describes an act that was cut from the result shown to the executor
- **THEN** the judge does not see that act either, and lists it as a hallucination

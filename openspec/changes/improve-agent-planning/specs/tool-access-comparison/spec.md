## ADDED Requirements

### Requirement: Unnecessary calls

The call judge SHALL label each call `correct`, `unnecessary` or `incorrect`. `unnecessary` means a call that is not wrong but adds nothing the answer needs, such as paging a list to count what an earlier result already counted. An `unnecessary` call SHALL become a `suboptimal` step, not an `incorrect` one. Reading an act or article found in an earlier step, to quote or cite it, SHALL be `correct`.

#### Scenario: Paging to recount
- **WHEN** the executor pages `gazette.list_acts` after `topics.list_topics` already gave the count
- **THEN** those calls are labeled `unnecessary` and their steps are `suboptimal`

#### Scenario: Reading the act a search found
- **WHEN** the executor calls `gazette.get_act` with an id that `gazette.search_acts` returned
- **THEN** the call is labeled `correct`

### Requirement: Call explanations in the report

The report of each run SHALL store the call judge's label and explanation for every call, in call order.

#### Scenario: Reading why a call was judged
- **WHEN** a call is labeled `incorrect`
- **THEN** the report shows the judge's explanation next to that call

### Requirement: Empty results are not hallucinations

The accuracy judge SHALL NOT count as a hallucination a statement that a search or list returned nothing for a stated period, when the tool result for that call was empty.

#### Scenario: An honest empty result
- **WHEN** the answer says the news search between 2026-11-09 and 2026-11-13 found nothing, and that search returned no articles
- **THEN** that statement is not listed as a hallucination

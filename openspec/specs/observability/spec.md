# observability Specification

## Purpose

Stable, project-wide names for telemetry, so dashboards, trace searches and alerts keep working as the code moves.

## Requirements

### Requirement: Project telemetry uses the sentinela prefix
Every span name, span attribute, resource attribute and metric the project defines SHALL start with `sentinela.`, except names that follow an external convention (`gen_ai.*` for model calls, `mcp.*` for MCP tool calls).

#### Scenario: A question's trace
- **WHEN** `make ask` answers a question
- **THEN** its root span is `sentinela.ask`, it carries `sentinela.cost_usd.total`, and its retrieval child is `sentinela.retrieve`

#### Scenario: Metrics
- **WHEN** a question is answered or an edition is ingested
- **THEN** the recorded metrics are `sentinela.question.duration`, `sentinela.question.cost`, `sentinela.ingest.*`, and no metric starts with `rag.`

#### Scenario: Conventions kept
- **WHEN** a model is called or a gazette MCP tool runs
- **THEN** the model span keeps its `gen_ai.*` attributes and the tool span keeps `mcp.tool <name>` and `mcp.*` attributes

### Requirement: Dashboard reads the current names
The provisioned Grafana dashboard SHALL query only metric and attribute names the code emits.

#### Scenario: After the rename
- **WHEN** the dashboard JSON is searched for `rag_` metric or label names
- **THEN** none are found, and every panel shows data after one ingestion, one `make ask` and one `make eval`

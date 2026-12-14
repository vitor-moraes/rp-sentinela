# Run `make` to list the targets.

-include .env
export

APP := cd app &&
# The agent judges (eval-agents, deliverables) use a stronger model than JUDGE_MODEL, which the RAG evaluation keeps.
AGENT_JUDGE_MODEL ?= anthropic/claude-sonnet-5.5
UV  := $(APP) uv run

.DEFAULT_GOAL := help
.PHONY: help up down logs logs-otel grafana psql db-reset migrate migration rollback install test ingest ask eval ingest-news reclean-news label-news mcp-gazette mcp-news mcp-topics gateway-check agent eval-agents digest digest-review digest-unpublish chat memory-forget deliverables deliverables-check

help: ## List the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

## --- Infra ---
up: ## Start Postgres + pgvector and the telemetry stack, and wait until healthy
	docker compose up -d --wait

down: ## Stop the containers (data is kept)
	docker compose down

logs: ## Follow the database logs
	docker compose logs -f db

logs-otel: ## Follow the telemetry stack logs
	docker compose logs -f otel

grafana: ## Print the Grafana URL (traces, metrics, logs, dashboard)
	@echo "http://localhost:$${GRAFANA_PORT:-3000}/d/overview  (user admin, password admin)"

psql: ## Open a psql shell in the database
	docker compose exec db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

db-reset: ## Drop the database volume, start again and migrate
	docker compose down -v
	$(MAKE) up migrate

## --- Migrations ---
migrate: ## Apply all pending migrations
	$(UV) alembic upgrade head

migration: ## Create a new migration: make migration name="add topics"
	@test -n "$(name)" || (echo 'usage: make migration name="what it does"' && exit 1)
	$(UV) alembic revision -m "$(name)"

rollback: ## Undo the last migration
	$(UV) alembic downgrade -1

## --- Dev ---
install: ## Install Python and the dependencies
	$(APP) uv sync

test: ## Run the unit tests
	$(UV) pytest

## --- Ingestion ---
ingest: ## Ingest editions: make ingest since=YYYY-MM-DD [until=YYYY-MM-DD] [force=1]
	@test -n "$(since)" || (echo 'usage: make ingest since=YYYY-MM-DD [until=YYYY-MM-DD] [force=1]' && exit 1)
	$(UV) python -m sentinela.ingestion.pipeline --since $(since) $(if $(until),--until $(until)) $(if $(force),--force)

ingest-news: ## Ingest the latest ACidade ON articles from the feed (only new ones are stored)
	$(UV) python -m sentinela.ingestion.news_pipeline

reclean-news: ## Re-apply the footer rules to stored news articles (re-embeds only the changed ones)
	$(UV) python -m sentinela.ingestion.news_pipeline --reclean

label-news: ## Label stored news articles with no topics or older-version topics (no download, no re-embedding)
	$(UV) python -m sentinela.ingestion.news_pipeline --label

## --- Questions and evaluation ---
ask: ## Ask one question: make ask q="Quem foi nomeado ...?" [k=8] [mode=hybrid|vector] [rerank=0|1] [top=3]
	@test -n "$(q)" || (echo 'usage: make ask q="your question" [k=8] [mode=hybrid|vector] [rerank=0|1] [top=3]' && exit 1)
	$(UV) python -m sentinela.rag.answer "$(q)" $(if $(k),-k $(k)) $(if $(mode),--mode $(mode)) $(if $(rerank),$(if $(filter 0,$(rerank)),--no-rerank,--rerank)) $(if $(top),--top $(top))

mcp-gazette: ## Run the gazette MCP server over stdio (MCP clients start it from .mcp.json)
	@$(UV) --quiet python -m sentinela.mcp_servers.gazette

mcp-news: ## Run the news MCP server over stdio (MCP clients start it from .mcp.json)
	@$(UV) --quiet python -m sentinela.mcp_servers.news

mcp-topics: ## Run the topics MCP server over stdio (MCP clients start it from .mcp.json)
	@$(UV) --quiet python -m sentinela.mcp_servers.topics

gateway-check: ## Start the MCP gateway, print each server's status and tools (non-zero exit if one is down)
	$(UV) python -m sentinela.gateway --check

agent: ## Answer one question with the agents: make agent q="..." [session=<id>] [memory=off] [json=1]
	@test -n "$(q)" || (echo 'usage: make agent q="your question" [session=<id>] [memory=off] [json=1]' && exit 1)
	$(UV) python -m sentinela.agents "$(q)" $(if $(session),--session $(session)) $(if $(filter off,$(memory)),--no-memory) $(if $(json),--json)

chat: ## Chat with the agents in one session: make chat [session=<id>] [memory=off]
	$(UV) python -m sentinela.agents --chat $(if $(session),--session $(session)) $(if $(filter off,$(memory)),--no-memory)

memory-forget: ## Delete a session's episodes and history: make memory-forget session=<id>
	@test -n "$(session)" || (echo 'usage: make memory-forget session=<id>' && exit 1)
	$(UV) python -m sentinela.agents --forget $(session)

deliverables: ## Run the tool-access comparison and write deliverables/ (Haiku agents, Sonnet judges): make deliverables [AGENT_JUDGE_MODEL=...]
	$(APP) JUDGE_MODEL=$(AGENT_JUDGE_MODEL) uv run python -m sentinela.evaluation.deliverables --generate

deliverables-check: ## Check deliverables/ against the brief, without calling a model: make deliverables-check
	$(UV) python -m sentinela.evaluation.deliverables

eval-agents: ## Evaluate the agents on the cross-server question set: make eval-agents [runs=3] [only=<question-id>]
	$(APP) JUDGE_MODEL=$(AGENT_JUDGE_MODEL) uv run python -m sentinela.evaluation.agents $(if $(runs),--runs $(runs)) $(if $(only),--only $(only))

eval-topics: ## Measure the topic classifier on the reference set (app/evals/topics.yaml)
	$(UV) python -m sentinela.evaluation.topics

eval: ## Score the question set on the RAG triad [k=8] [mode=hybrid|vector] [rerank=0|1] [top=3]
	$(UV) python -m sentinela.evaluation.run $(if $(k),-k $(k)) $(if $(mode),--mode $(mode)) $(if $(rerank),$(if $(filter 0,$(rerank)),--no-rerank,--rerank)) $(if $(top),--top $(top))

digest: ## Start a topic digest: make digest topic=health since=2026-12-10 until=2026-12-11
	@test -n "$(topic)" -a -n "$(since)" -a -n "$(until)" || (echo 'usage: make digest topic=<key> since=YYYY-MM-DD until=YYYY-MM-DD' && exit 1)
	$(UV) python -m sentinela.digests.cli start --topic "$(topic)" --since "$(since)" --until "$(until)"

digest-review: ## Review pending digests, or one run: make digest-review [id=<run> decision=approve|refuse reason="..."]
	$(UV) python -m sentinela.digests.cli review $(if $(id),--id "$(id)") $(if $(decision),--decision "$(decision)") $(if $(reason),--reason "$(reason)")

digest-unpublish: ## Take a published digest out of circulation: make digest-unpublish id=<digest> reason="..."
	@test -n "$(id)" -a -n "$(reason)" || (echo 'usage: make digest-unpublish id=<digest> reason="..."' && exit 1)
	$(UV) python -m sentinela.digests.cli unpublish --id "$(id)" --reason "$(reason)"

# Proposal

## Why

The Python package is called `rag`, but it now holds the whole project: ingestion, retrieval and answers, evaluation, telemetry, award queries and the gazette MCP server. The name no longer says what it contains, and the flat layout puts the RAG modules (`retrieval`, `keyword`, `rerank`, `answer`) next to the shared core (`config`, `db`, `telemetry`). It also hides where the next pieces should go (the news and notifications servers, the agents, the digest). The package is small enough to move now; it will only get more expensive.

## What Changes

- **BREAKING (internal)** Rename the package `rag` to `sentinela` (`app/src/sentinela`, project name `sentinela` in `pyproject.toml`), grouped by role:
  - shared core at the root: `config`, `db`, `telemetry`, `llm`, `embeddings`;
  - `ingestion/`: unchanged;
  - `rag/`: `retrieval`, `keyword`, `rerank`, `answer`;
  - `evaluation/`: unchanged;
  - `gazette/queries.py`: the read queries over acts and awards, moved out of the MCP layer so the digest can use them without MCP;
  - `mcp_servers/gazette.py`: the MCP adapter (was `servers/gazette.py`).
- **BREAKING (observability)** Rename every telemetry name that starts with `rag.` to `sentinela.`: span names (`sentinela.ask`, `sentinela.retrieve`, `sentinela.search.*`, `sentinela.rerank`…), span attributes (`sentinela.cost_usd.total`, `sentinela.mode`…), the `sentinela.entrypoint` resource attribute and the metrics (`sentinela.question.*`, `sentinela.ingest.*`, `sentinela.llm.cost`, `sentinela.eval.score`). The Grafana dashboard queries move to the new names. Old series stay in storage under the old names and are no longer shown. `mcp.*` and `gen_ai.*` names do not change.
- Every command keeps its `make` target; the module paths behind them change (`python -m sentinela.rag.answer`, `sentinela.evaluation.run`, `sentinela.ingestion.pipeline`, `sentinela.mcp_servers.gazette`), and so does `.mcp.json`.
- Reorganize the docs to mirror the code: `docs/rag/ingestion.md` moves to `docs/ingestion/`; `docs/rag/` keeps retrieval and evaluation; `docs/mcp/` stays. Links in the README and between docs are updated.
- Update the debug notebook's imports; its name stays (it debugs the RAG flow).
- Change the default `PROJECT_NAME` from `rag-app` to `rp-sentinela` in `.env.example`, `compose.yaml` (project name and Grafana folder), the settings default in `config.py` and `docs/setup.md`. It names the Docker Compose project, the Grafana dashboard folder, the telemetry `service.name` and the HTTP User-Agent. The local `.env` already sets `rp-sentinela`, so the running stack, its volumes (`rp-sentinela_pgdata`, `rp-sentinela_otel-data`) and the service name do not change; only a fresh checkout without the variable gets the new default.

**Out of scope**

- Any behavior change: same tools, answers, queries, scores and data.
- Archived changes in `openspec/changes/archive/`: they are history and keep the old paths.
- Database schema and migrations (no names change there).

**Guardrails touched**

None. No data, prompts, sources or outputs change; the gazette MCP server stays read-only.

## Capabilities

### New Capabilities

- `observability`: how the project names its telemetry (spans, attributes, metrics) so dashboards and trace searches can rely on stable names.

### Modified Capabilities

None. The existing specs describe behavior, not module paths or telemetry names.

## Impact

- **Code**: every module moves (`git mv`, then imports updated); `app/pyproject.toml` (project name, package path), `app/uv.lock`, `app/alembic.ini`, `app/migrations/env.py`.
- **Commands**: `Makefile` module paths, `.mcp.json`; the make targets themselves do not change.
- **Tests**: imports, monkeypatch targets (`"rag.retrieval..."` strings) and the asserted telemetry names.
- **Observability**: 58 `rag.*` names in the code; 17 metric references in `infra/grafana/dashboards/overview.json`. The dashboard history restarts from the rename.
- **Docs**: README (layout table, docs index), `docs/observability.md`, `docs/commands.md`, `docs/mcp/gazette.md`, the moved ingestion doc and every link to it; `openspec/config.yaml` if it names paths.
- **Config defaults**: `.env.example`, `compose.yaml`, `config.py`, `docs/setup.md` (`PROJECT_NAME` default).
- **Local environments**: `make install` after pulling, since the installed package name changes. An environment whose `.env` still sets `PROJECT_NAME=rag-app` keeps working as is; switching it to `rp-sentinela` would make Compose start new, empty volumes (see design).

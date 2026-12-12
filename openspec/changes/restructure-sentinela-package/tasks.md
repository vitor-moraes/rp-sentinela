## 1. Package move

- [ ] 1.1 `git mv` the modules into the target layout under `app/src/sentinela/` (core at the root; `rag/`, `gazette/`, `mcp_servers/` with `__init__.py`; `ingestion/` and `evaluation/` unchanged inside)
- [ ] 1.2 Update `app/pyproject.toml` (project name `sentinela`, package path), run `uv sync`, and update `app/alembic.ini` and `app/migrations/env.py`
- [ ] 1.3 Rewrite imports and string module targets in `app/src`, `app/tests` and the notebook with a mapping script; grep confirms no `rag.` module paths or `src/rag` remain outside telemetry names and archived changes
- [ ] 1.4 Update the `Makefile` module paths and `.mcp.json`; the stdio test starts `sentinela.mcp_servers.gazette`
- [ ] 1.5 Change the `PROJECT_NAME` default from `rag-app` to `rp-sentinela` in `.env.example`, `compose.yaml` (both places) and `config.py`; `docker compose config` with the local `.env` still names the project `rp-sentinela` and the same volumes
- [ ] 1.6 `make test` passes

## 2. Telemetry names

- [ ] 2.1 Rename every `rag.` span, attribute, resource attribute and metric name in `app/src` to `sentinela.`, keeping `gen_ai.*` and `mcp.*`
- [ ] 2.2 Update the asserted names in the tests and add a guard test that no string literal in the package starts with `rag.`
- [ ] 2.3 Rename `rag_` metric and label names in `infra/grafana/dashboards/overview.json` to `sentinela_`
- [ ] 2.4 `make test` passes

## 3. Docs

- [ ] 3.1 `git mv docs/rag/ingestion.md docs/ingestion/README.md` and fix its relative links
- [ ] 3.2 Update the README (layout table, docs index, command paths), `docs/commands.md`, `docs/observability.md` (new names, note on the history restart), `docs/mcp/gazette.md`, `docs/setup.md` (`make install` after the rename; `PROJECT_NAME` default `rp-sentinela` and the warning that changing it in an existing `.env` points Compose at new volumes) and every link to the moved doc
- [ ] 3.3 Check that every relative markdown link in `README.md` and `docs/` resolves to a file

## 4. Verification

- [ ] 4.1 Run `make ask` once and confirm the trace in Grafana is `sentinela.ask` with `sentinela.retrieve` and `sentinela.rerank` under it
- [ ] 4.2 Run `make ingest` for one day with `force=1` and `make eval`, then confirm every dashboard panel shows data under the new names
- [ ] 4.3 Start the gazette server from `.mcp.json` (stdio test and one tool call) and confirm `mcp.tool` traces are unchanged

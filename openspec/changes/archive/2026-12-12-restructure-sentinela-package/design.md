# Design

## Context

See proposal.md. The package `rag` (26 modules) is imported by every test, the Alembic env, the Makefile, `.mcp.json` and the notebook. Telemetry names are spelled as string literals across the code (58 distinct `rag.*` names) and as Prometheus names (`rag_question_duration_seconds_bucket`, `rag_source`…) in the dashboard JSON.

## Goals / Non-Goals

**Goals**

- A package name and layout that say what each part is, with room for the next servers and agents.
- One rename, done mechanically and verified by the existing tests plus a run of each command.
- `git log --follow` still works for every moved file.

**Non-Goals**

- Any behavior change or refactor beyond moving modules and renaming.
- Moving data between Docker volumes: the local stack already runs as `rp-sentinela`.
- Keeping backward-compatible `rag` import aliases: nothing outside this repo imports the package.

## Decisions

1. **Target layout.**

   ```
   app/src/sentinela/
     config.py db.py telemetry.py llm.py embeddings.py   # shared core
     ingestion/                                         # unchanged inside
     rag/          retrieval.py keyword.py rerank.py answer.py
     evaluation/   run.py triad.py
     gazette/      queries.py
     mcp_servers/  gazette.py
   ```

   `embeddings` stays in the core because ingestion and retrieval both use it; `llm` too (answers and the judge). `gazette/` is the read model of the gazette data, used by the MCP server now and the digest later; `mcp_servers/` only adapts it.

2. **Move with `git mv`, then rewrite imports with a script.** A small script maps old module paths to new ones (`rag.retrieval` → `sentinela.rag.retrieval`, `rag.servers.queries` → `sentinela.gazette.queries`, `rag.config` → `sentinela.config`…), longest path first, and applies it to `from`/`import` lines and to string targets in tests (`monkeypatch.setattr("rag.…")`). The moves and the rewrite land in the same commit, so every commit builds. *Alternative:* edit by hand; too many files to do without misses.

3. **Telemetry names in one pass, with a guard test.** Replace the `"rag.` prefix in string literals in `app/src` and `app/tests` with `"sentinela.`, and `rag_` with `sentinela_` in the dashboard JSON. A test walks the package source and fails if any string literal starts with `rag.`, so a later edit cannot bring the old prefix back. The resource attribute `rag.entrypoint` becomes `sentinela.entrypoint`.

4. **Docs mirror the code at the top level only.** `docs/ingestion/README.md` (moved from `docs/rag/ingestion.md`), `docs/rag/` (retrieval, evaluation), `docs/mcp/` (unchanged). Links are fixed by search; a link check (every relative markdown link resolves to a file) runs before the commit.

5. **No compatibility shims.** The only consumers are this repo and `.mcp.json`, which change in the same commit. A shim would keep the old name alive for no one.

6. **`PROJECT_NAME` default becomes `rp-sentinela`.** It is the deployment name (Compose project, Grafana folder, `service.name`, User-Agent), so it follows the repo name, not the package name. Only defaults change; an explicit `.env` value wins. The setup doc warns that changing the value in an existing `.env` makes Compose use new volumes named after it, so the data would have to be copied or re-ingested.

7. **Order of commits.** (1) package move and imports; (2) telemetry names and dashboard; (3) docs. Each passes `make test`.

## Risks / Trade-offs

- **Dashboard history restarts.** Old series keep the old names; panels show only data recorded after the rename. Accepted (chosen explicitly); the observability doc says when it happened.
- **Stale installs.** A venv built before the rename has a `rag` distribution installed. Mitigation: `uv sync` (the setup doc and the commit message say so); the tests import `sentinela` and fail clearly otherwise.
- **Missed string references.** Monkeypatch targets and `python -m` paths are strings. Mitigation: grep for `rag.` and `src/rag` after the rewrite, then run every make target once (`ask`, `eval` against a cached report is not possible, so one real `make eval` run; `ingest` for one day with `force=1`; the MCP server via its stdio test).

## Migration Plan

1. Pull, then `make install`. Keep `PROJECT_NAME` in `.env` as it is (this machine already uses `rp-sentinela`).
2. No database or data changes.
3. Rollback: revert the commits and `uv sync`.

## Open Questions

None.

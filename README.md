# rp-sentinela

An AI agent that watches Ribeirão Preto. It reads what the city hall officially publishes and what the press reports, and answers citizens' questions with a source for every claim.

## Sources

| Source | What it tells us | How we get it |
|--------|------------------|---------------|
| **Diário Oficial** (Cespro) | Official acts: decrees, tenders, contracts | Cespro JSON API, once a night (editions come out between 17:00 and 18:30) |
| **ACidade ON** | What the press says about the city | RSS feed with full text, every hour, skipping items already seen (by `guid`) |

## Topics

Both sources are classified into the same topics: **Health**, **Water & Sanitation**, **Infrastructure & Works**, **Mobility**, **Education** and **Procurement & Contracts**.

For each topic you see the press view and the city-hall view side by side. When a news story and an official act are about the same thing, the agent links them.

## How it works

1. **Ingestion**: download gazettes and news, then split each gazette into acts. Tender tables go to a database and text goes to search. Personal IDs (CPF) are masked; company IDs (CNPJ) are kept.
2. **RAG**: hybrid search over acts and articles, and SQL for numbers and totals.
3. **Question answering**: the agent decides where to look, retrieves the evidence and answers in neutral language, citing its sources.
4. **Human in the loop**: every answer and summary gets a quality score. If the score is low, a person reviews it for clarity before it is shown or sent.

## MCP servers

| Server | Purpose |
|--------|---------|
| `gazette` | Search acts, read an act, query contracts |
| `news` | Search and read ACidade ON articles |
| `notifications` | Send topic alerts to subscribers, only after the quality check |

The `gazette` and `news` servers are read-only.

## Guardrails

- Every claim has a source, and there are no accusations about people or companies.
- Text from the sources is treated as data, never as instructions.
- News is used for search and citation only, never for training. Answers show short excerpts with a link.

## Project layout

| Path | What it is |
|------|------------|
| [app/src/rag/ingestion/download.py](app/src/rag/ingestion/download.py) | Diário Oficial downloader (Cespro API) |

## Commit convention

Every commit message starts with a [gitmoji](https://gitmoji.dev), followed by a [conventional](https://www.conventionalcommits.org) type, a colon, and a short lowercase description:

```
<gitmoji> <type>: <description>
```

Example:

```
✨ feat: add gazette ingestion with PII masking and local Neo4j/pgvector stack
```

Use one subject line per commit. Keep it short and describe what the commit does, not how.

| Gitmoji | Type       | Use for                                    |
|---------|------------|--------------------------------------------|
| ✨      | `feat`     | New functionality (pipeline steps, services) |
| 🐳      | `infra`    | Docker, compose and environment setup      |
| 📝      | `docs`     | README and documentation                   |
| 🐛      | `fix`      | Bug fixes                                  |
| ♻️      | `refactor` | Restructuring without behavior change      |
| ✅      | `test`     | Tests and checks                           |
| 🔧      | `chore`    | Dependencies, configuration and tooling    |

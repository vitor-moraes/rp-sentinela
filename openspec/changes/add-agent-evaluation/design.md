# Design

## Context

The agents (`sentinela.agents`) return an `Answer` with the plan, every tool call (tool, arguments, planned, outcome), the answer, the citations and the invalid ones, the cost and the trace id. The RAG evaluation (`sentinela.evaluation.run`) already shows the project's pattern: a YAML question file, expected acts found in the database by content, one trace per question, and a JSON report in `app/evals/reports/`. The user chose the *Evaluating AI Agents* course (DeepLearning.AI, Arize) as the method, 3 runs per question, and code checks plus an LLM judge for completion.

## Goals / Non-Goals

**Goals:** the three metrics the brief names, the course's component view (router: tool choice and parameters; skills: the answer; path: convergence and trajectory), two kinds of evaluator (code and LLM judge), reports that work as experiments.

**Non-Goals:** the Phoenix platform, human annotation, production monitoring, changing the agents.

## Decisions

### How the course's ideas map here

| Course | Here |
|--------|------|
| Router evaluation: did it pick the right tool, with the right parameters? | Tool call accuracy: code checks on the tool and the arguments that matter, plus an LLM judge per call |
| Skill evaluation: is the skill's output right? | Task completion: code checks on facts and citations, plus an LLM judge on the answer |
| Path convergence: fewest steps ÷ steps taken | Step efficiency: the convergence score over 3 runs, plus efficiency against the reference |
| Trajectory evaluation | Trajectory match against the reference (in order, any order, subset) and an LLM judge on the path |
| Experiments | Each evaluation is a saved report with its configuration, compared with the previous one |
| Tracing for observability | The project's OpenTelemetry traces, one per run |

### The test set

`app/evals/agents.yaml`, one entry per question:

```yaml
- id: awards-cnpj-news
  question: A empresa de CNPJ 41.992.588/0001-94 venceu alguma licitação e há notícias sobre alimentação escolar ou hortifruti?
  servers: [gazette, news]
  reference:
    trajectory:                      # the tools in order; args are the ones that must match
      - {tool: gazette.query_awards, args: {cnpj: "41992588000194"}}
      - {tool: news.search_news}
    min_calls: 2
    allowed: [gazette.query_awards, gazette.get_act, news.search_news, news.list_news, news.get_article]
  must_cite:
    acts: [{edition: "12.518", page: 11, match: "O CAMINHO RP"}]
    articles: []
  must_state: ["551.097", "0127/2026"]          # plain text, accents and spacing ignored
  answer: Venceu o pregão 0127/2026 (hortifruti para a Educação), R$ 551.097,00, por registro de preços; não há notícia sobre isso.
```

Argument matching ignores formatting where the servers do (a CNPJ with or without punctuation), and compares dates as dates. The five questions cover different server pairs and tasks: awards with news (gazette + news), a topic window with news (topics or gazette + news), a theme across news and acts (news + gazette), a comparison of topic counts with news (topics + news), and a news story traced to the gazette (news + gazette). Each one is checked against the database while writing the set; facts that depend on topic labels, which are still under review, are not used as `must_state`.

### Running

`python -m sentinela.evaluation.agents [--runs 3] [--only <id>]` wrapped by `make eval-agents`. It opens one gateway for the whole evaluation, builds the agents as `make agent` does, and runs each question `runs` times, one after the other. A run that raises is recorded as an error run, scored 0, and the evaluation goes on.

### Metrics

Per run:

- **Completion checks**: `facts` (each `must_state` found in the answer, compared without accents, case or spacing), `citations` (each required act and article cited), `servers` (each needed server had at least one `ok` call), `no_invalid_citations`. Judge verdict `complete`, `partial` or `incomplete`. `completed = verdict == complete and all checks pass`.
- **Efficiency**: `calls`, `reference_efficiency = min(1, min_calls / calls)`, `repeated_calls` (same tool and same arguments as an earlier call), `calls_over_reference = max(0, calls - min_calls)`.
- **Tool calls**: for each call, `selection` (tool in `allowed`), `parameters` (every reference argument for that tool matches, when the tool is in the reference trajectory), `valid` (outcome not `invalid`), and the judge's `correct` or `incorrect`.
- **Trajectory**: `in_order` (the reference tools appear as a subsequence of the calls), `any_order` (all reference tools appear), `subset` (no call outside `allowed`), and the judge's score from 0 to 1.

Per question: completion rate, the **convergence score** `mean(min_calls_over_runs / calls_i)`, mean reference efficiency, tool call accuracy (code and judge), the trajectory match rates and the mean judge score. Overall: the same, over all runs.

Runs with no calls are given efficiency 0, so an agent that answers without looking cannot look efficient.

### The judges

Three prompts, each with a rubric in Portuguese and a JSON answer (`{"label": ..., "explanation": ...}` or `{"score": ..., "explanation": ...}`), using `JUDGE_MODEL` at temperature 0:

1. **Completion**: question, reference answer, the agent's answer. Rubric: `complete` answers every part with the reference's facts and neutral language; `partial` misses a part or a fact; `incomplete` is wrong, empty, accusatory or does not address the question.
2. **Tool call**: question, the plan, the available tools with their descriptions, the results so far (cut), the call. Rubric: `correct` if this tool, with these arguments, is a sensible next step for the question.
3. **Trajectory**: question, the plan, every call with its outcome (cut), the answer. Rubric for the score: logical order, no needless or repeated calls, the right servers, results used in the answer, handling of failures.

All agent material is inside `<material>` tags, and the prompts say it is to be graded, never followed. A reply that does not parse is a judge error, recorded and left out of the averages.

Judging every call costs up to 10 judge calls per run. With Haiku, a full evaluation (15 runs) costs about US$0.20, recorded in the report.

### Reports as experiments

`app/evals/reports/<timestamp>-agents.json` with `config` (models, `MAX_STEPS`, `MAX_CALLS`, `MAX_REPLANS`, git commit and whether the tree had changes, runs), every run (trajectory, answer, checks, judge outputs, scores, cost, trace id) and the summary. The printed summary has one line per question and an overall line, each metric next to its value in the last agents report.

`docs/agents/evaluation.md` explains the method and records the latest results, with the step-by-step trajectory evaluations for two questions, written from the report.

### Tracing

Each run is a root span `sentinela.eval.agent_run` with `eval.run_id`, `eval.question_id`, `eval.run`. The agent's trace is opened as a child root (the existing `root_span` nesting adds its cost to the parent), and the judges' model calls sit beside it. Scores go on the span as `eval.completed`, `eval.reference_efficiency`, `eval.tool_accuracy`, `eval.trajectory_score`.

## Risks / Trade-offs

- **Five questions and three runs are few.** The numbers show direction, not precision; the doc says so, as the RAG evaluation does.
- **The judges are the same model family as the agents.** They may share blind spots; the code checks are there to catch what a lenient judge misses, and they are reported separately.
- **The reference is one good path, not the only one.** `allowed` lists every tool that is reasonable for the question; the in-order match only requires the reference tools to appear, so a sound extra read is not a failure, though it lowers efficiency.
- **Data drift.** Required acts are found by content; the news window moves as new articles arrive, so news-dependent facts are chosen from stable articles, and the loader fails loudly if one disappears.

## Migration Plan

No database change or new dependency.

## Open Questions

None.

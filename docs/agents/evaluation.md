# Agent evaluation

`make eval-agents` runs the planner and executor agents on five cross-server questions, several times each, and scores every run. It follows the agent evaluation method of the *Evaluating AI Agents* course (DeepLearning.AI with Arize): each part of the agent gets its own evaluator, and runs are kept as experiments that can be compared.

Code: [app/src/sentinela/evaluation/agents.py](../../app/src/sentinela/evaluation/agents.py) (question set, judges, runner, report) and [agent_metrics.py](../../app/src/sentinela/evaluation/agent_metrics.py) (the metrics, without models).

```bash
make eval-agents                      # 5 questions x 3 runs
make eval-agents runs=5               # more runs, for a steadier convergence score
make eval-agents only=water-acts-news # one question
```

It needs `make up`, the editions and news ingested, and `OPENROUTER_API_KEY`. The agents cost about US$0.04 per evaluation with Haiku. The judges run on `AGENT_JUDGE_MODEL` (Sonnet 5.5 by default; `make eval-agents AGENT_JUDGE_MODEL=...` changes it), and their calls are not counted in the report's cost. `JUDGE_MODEL` stays the judge of the RAG evaluation.

## How the course's ideas map here

| Course | Here |
|--------|------|
| Router evaluation: did it pick the right tool, with the right parameters? | **Tool call accuracy**: each call checked in code (the tool is allowed, the arguments that matter match the reference, the gateway did not refuse it) and by a judge (`correct` or `incorrect`) |
| Skill evaluation: is the output right? | **Task completion**: code checks (facts stated, required acts and articles cited, every server of the reference path answered, no invalid citations) and a judge (`complete`, `partial`, `incomplete`). A run is completed only when the judge says `complete` and every check passes |
| Path convergence | **Convergence score**: for each question, the fewest calls among its runs divided by each run's calls, averaged. A run that repeats reads scores lower |
| Trajectory evaluation | **Trajectory match** against the reference path (in order, any order, subset) and a judge's score for the whole path, from 0 to 1 |
| Experiments | Each evaluation is saved as a report with its configuration (models, limits, git commit). The printed summary shows the previous overall figures next to the new ones |
| Observability | One trace per run, `sentinela.eval.agent_run`, with the agent's trace inside and the scores as attributes |

## The question set

[app/evals/agents.yaml](../../app/evals/agents.yaml) has five questions. Each needs at least two servers and has a reference path: the tools in order, the arguments that must match, the fewest calls, the tools that are reasonable (`allowed`), the acts and articles the answer must cite, and the facts it must state. Required acts are found in the database by edition, page and text, so they still resolve after re-ingestion.

| Question | Servers | Reference path |
|---|---|---|
| `awards-cnpj-news` | gazette, news | `query_awards` for the CNPJ, then `search_news` |
| `health-acts-news` | gazette, news | `list_acts` with topic `health`, then `search_news` |
| `water-acts-news` | gazette, news | `search_news`, then `search_acts` |
| `education-acts-news` | gazette, news | `list_acts` with topic `education`, then `search_news` |
| `education-procurement-awards` | gazette, topics | `topic_items` for procurement, then `query_awards` |

## The metrics

**Completion** has code checks and a judge. The code checks list what is missing: `facts` (each required fact in the answer, without accents, case or spacing), `citations` (each required act or article cited and valid), `servers` (each server on the reference path answered `ok`) and `invalid_citations`. The judge reads the whole answer and compares it with the reference answer. It says `complete` when the answer gives the reference's key facts without contradicting it: references give key facts and sometimes only examples, so correct extra facts, more items or more detail do not make an answer `partial`. Whether extra facts are supported by the sources is checked by the hallucination judge of the deliverables.

**Step efficiency** has three numbers per run: `calls`, `efficiency` (the reference's minimum calls over the calls used, at most 1; a run with no calls scores 0), and `repeated_calls` (the same tool with the same arguments as an earlier call). Per question, the **convergence score** compares the runs that finished.

**Tool call accuracy** is per call: `selection` (the tool is in `allowed`), `parameters` (the arguments the reference sets match; CNPJs and dates are compared in a normalised form), and `valid` (the gateway did not refuse the call). A later page of the same list (the reference's arguments plus an offset) keeps the match. The judge labels each call `correct`, `unnecessary` or `incorrect` from the question, the coverage lines the sources state, the plan, the earlier calls of the run and the call itself. A later page of a list is `correct` when the question needs the whole list, a news window inside the stated coverage is not invented, and a search over the period the question asks for is `correct` even outside the source's coverage, since its empty result is the answer.

**Trajectory** is matched in three ways against the reference tools: `in_order` (they appear in that order among the calls), `any_order` (they all appear) and `subset` (no call falls outside `allowed`). The judge scores the whole path from 0 to 1. It gets the coverage lines and tool descriptions the agent had, the path, the tool results as the executor was shown them, and the whole answer.

Judges see the agent's material only inside `<material>` tags, with a rule that it is to be graded and never followed. Judges reply in a JSON schema (`json_schema`), because some models, Sonnet 5.5 among them, refuse a forced tool choice. A judge reply that does not parse, or a judge call the provider refuses, is recorded as a judge error. The run then has no completion label and counts as not completed.

## Latest results

Six rounds of `make eval-agents` (5 questions × 3 runs each) with the planner and executor on Haiku 5.5 and the judges on Sonnet 5.5, with no judge error. Reports `20261214-062259`, `-063201`, `-071807`, `-072423`, `-073031` and `-073625` in `app/evals/reports/`. The figures are the means over the six rounds.

| Question | Completion | Convergence | Efficiency | Tool accuracy (code) | Tool accuracy (judge) | Trajectory score | In order |
|---|---|---|---|---|---|---|---|
| `awards-cnpj-news` | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.94 | 1.00 |
| `health-acts-news` | 0.83 | 1.00 | 0.67 | 1.00 | 1.00 | 0.93 | 1.00 |
| `water-acts-news` | 0.94 | 1.00 | 1.00 | 1.00 | 1.00 | 0.95 | 1.00 |
| `education-acts-news` | 1.00 | 1.00 | 1.00 | 0.81 | 0.92 | 0.91 | 0.39 |
| `education-procurement-awards` | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.95 | 1.00 |
| **mean over the questions** | **0.96** | **1.00** | **0.93** | **0.96** | **0.98** | **0.93** | **0.88** |

The round's printed overall convergence (0.93) compares every run with the single fewest-call run of any question, so it is lower than the mean of the per-question values.

One round after the executor's rule on counts (report `20261214-092824`) stayed at the same level: completion 0.93, efficiency 0.93, tool accuracy 0.93 in code and 1.00 by the judge, trajectory 0.93.

Against the first round with the same models before these changes (report `20261213-220951`: completion 0.60, efficiency 0.79, tool accuracy 0.87 in code and 0.93 by the judge, trajectory 0.55):

1. **Part of the gain is the agent.** The executor answers only what is asked, the planner fills the arguments the question gives and plans no confirmation steps. Efficiency rose from 0.79 to 0.93 under the same judge.
2. **Part of the gain is the measurement.** The judges read only the first 4,000 characters of the answer, the trajectory judge had no tool results and no coverage lines, the call judge did not see earlier calls, and a later page of a list failed the parameter check. Those faults scored correct runs as wrong.
3. **The judge matters.** With the same code, a Haiku judge gave completion 0.80 and trajectory 0.76 (report `20261213-234317`) and contradicted its own rubric; the Sonnet judge was steady over six rounds.
4. **What is left:** `health-acts-news` reads its 52 acts in two pages, one call more than the reference's minimum (efficiency 0.67). `education-acts-news` filters by `department` and `act_type` instead of the reference's `topic`, which the code check counts as a parameter miss (0.81) and the in-order match as another path (0.39). The reference is one good path, not the only one.

## Trajectory evaluations

These two examples come from report `20261212-154223`, before the changes above. They show how the trajectory judge reads a path.

### Awards and news, run 1 (trajectory score 0.72)

| # | Call | Status | Judge (per call) |
|---|---|---|---|
| 1 | `gazette.query_awards` `{cnpj: 41.992.588/0001-94}` | ok | correct |
| 2 | `news.search_news` `{query: "alimentação escolar hortifruti"}` | ok | correct |
| 3 | `gazette.get_act` `{act_id: 1482}` | ok | incorrect |
| 4 | `news.get_article` `{article_id: 35}` | ok | incorrect |

The plan was `query_awards`, `get_act`, `search_news`, `get_article`. The path is logical and every call returned `ok`, but the judge notes the weak points: the act read in call 3 is the one the award query already named, and article 35 is about Christmas baskets, not school food, so reading it was not needed. Both `get_act` and `get_article` came out of the plan's extra steps rather than from a finding. The answer states the award correctly and says that no news on school food was found, which is the reference answer. Completion was `partial`, because the total R$ 551.097,00 appears but the judge did not read it as the registered price.

### Water and news, run 1 (trajectory score 0.45)

| # | Call | Status | Judge (per call) |
|---|---|---|---|
| 1 | `news.search_news` `{query: "falta de água Ribeirão Preto", since: 2026-11-09, until: 2026-11-13}` | ok, no results | correct |
| 2 | `gazette.search_acts` `{question: "abastecimento de água Ribeirão Preto", ...}` | ok | correct |
| 3 | `gazette.get_act` `{act_id: 1459}` | ok | incorrect |

The plan also had `news.get_article`, which was never called, because the search returned nothing. Two things went wrong here:
- **The news window was too narrow.** The planner passed the acts' window (09/11 to 13/11) to the news search. The article the reference expects, "6 bairros de Ribeirão podem ficar sem água" (six neighbourhoods of Ribeirão may go without water), is dated 11/12, so it was out of range. The judge marked `get_act` as `incorrect` for the act it chose; the wider problem is that the window was copied from the other question.
- **The answer did not follow the results.** It said no news about water was found, which the wider search would have contradicted, and it cited the hearing act (1459) without mentioning it as the most relevant one.

This run is the clearest evidence for the planner's prompt: a question with no explicit date should not take the window of another part of the same question. The fix belongs to a later change, compared through this report.

## Limits

- Five questions and three runs show direction, not precision. A difference of one completed run is noise.
- The judges (Sonnet 5.5, `AGENT_JUDGE_MODEL` in the Makefile) are a stronger model than the agents (Haiku 5.5) but from the same family, so they may share its blind spots. The code checks are reported separately for that reason. The judges' cost is not in the reports.
- The reference path is one good path. `allowed` lists the reasonable alternatives, but the in-order match only counts the reference tools.
- Data changes: the required acts are found by content, but news moves as new articles arrive, so a reference article may age out of the window.
- The provider sometimes answers 400 for a valid request; each run is retried once, and a run that still fails is recorded as an error.

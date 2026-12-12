# Agent evaluation

`make eval-agents` runs the planner and executor agents on five cross-server questions, several times each, and scores every run. It follows the agent evaluation method of the *Evaluating AI Agents* course (DeepLearning.AI with Arize): each part of the agent gets its own evaluator, and runs are kept as experiments that can be compared.

Code: [app/src/sentinela/evaluation/agents.py](../../app/src/sentinela/evaluation/agents.py) (question set, judges, runner, report) and [agent_metrics.py](../../app/src/sentinela/evaluation/agent_metrics.py) (the metrics, without models).

```bash
make eval-agents                      # 5 questions x 3 runs
make eval-agents runs=5               # more runs, for a steadier convergence score
make eval-agents only=water-acts-news # one question
```

It needs `make up`, the editions and news ingested, and `OPENROUTER_API_KEY`. A full run costs about US$0.05 with Haiku.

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

**Completion** has code checks and a judge. The code checks list what is missing: `facts` (each required fact in the answer, without accents, case or spacing), `citations` (each required act or article cited and valid), `servers` (each server on the reference path answered `ok`) and `invalid_citations`. The judge compares the answer with the reference answer.

**Step efficiency** has three numbers per run: `calls`, `efficiency` (the reference's minimum calls over the calls used, at most 1; a run with no calls scores 0), and `repeated_calls` (the same tool with the same arguments as an earlier call). Per question, the **convergence score** compares the runs that finished.

**Tool call accuracy** is per call: `selection` (the tool is in `allowed`), `parameters` (the arguments the reference sets match; CNPJs and dates are compared in a normalised form), and `valid` (the gateway did not refuse the call). The judge gives `correct` or `incorrect` for each call from the question, the plan and the call.

**Trajectory** is matched in three ways against the reference tools: `in_order` (they appear in that order among the calls), `any_order` (they all appear) and `subset` (no call falls outside `allowed`). The judge scores the whole path from 0 to 1.

Judges see the agent's material only inside `<material>` tags, with a rule that it is to be graded and never followed. A judge reply that does not parse is recorded as a judge error and left out of the averages.

## Latest results

Report `20261212-154223-agents.json`, 5 questions × 3 runs. Two runs failed on the provider's side (a 400 from OpenRouter, on the same question, retried once) and are counted as errors, not as runs with a score.

| Question | Completion | Convergence | Efficiency | Tool accuracy (code) | Tool accuracy (judge) | Trajectory score | In order |
|---|---|---|---|---|---|---|---|
| awards-cnpj-news | 0.33 | 0.89 | 0.44 | 0.75 | 0.44 | 0.64 | 1.00 |
| health-acts-news | 0.00 | 0.72 | 0.72 | 0.81 | 0.64 | 0.53 | 1.00 |
| water-acts-news | 0.00 | 1.00 | 0.67 | 1.00 | 0.67 | 0.56 | 1.00 |
| education-acts-news | 0.00 | 0.89 | 0.44 | 0.78 | 0.67 | 0.64 | 1.00 |
| education-procurement-awards | 0.00 | 1.00 | 0.67 | 1.00 | 1.00 | 0.60 | 0.00 |
| **overall** | **0.07** | **0.39** | **0.59** | **0.86** | **0.66** | **0.59** | **0.86** |

The overall convergence is lower than the per-question values because the convergence of each question compares only runs of that question, while the overall figure compares all runs against the single fewest-call run.

What these numbers say, in order of weight:

1. **Completion is low, and most failures are a judge saying `partial`.** The answers are often correct and also add material the reference does not have, and the judge grades that as partial. The rubric and the reference answers need a second look before the completion rate means much. The code checks are the firmer signal: `water-acts-news` failed its citation check in every run, because the news search was limited to the acts' window (09/11 to 13/11), which left out the article of 11/12.
2. **The planner's reference and the agent disagree on the path, and the trajectory score notices.** `education-procurement-awards` never calls `topics.topic_items` (in order 0.00), but it answers from `query_awards` alone. The in-order match is strict about a path the question does not require; the judge's score is the better guide there.
3. **Repeated reads are rare, but calls per question vary a lot** (efficiency 0.44 to 0.72), most of it from extra `get_article` and `get_act` calls.
4. **Tool accuracy is high in code (0.86).** The judge is stricter (0.66): it marks calls as `incorrect` for arguments such as a search window that is too narrow, which the code does not catch.

## Trajectory evaluations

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
- The judges use the same model family as the agents, so they may share its blind spots. The code checks are reported separately for that reason.
- The reference path is one good path. `allowed` lists the reasonable alternatives, but the in-order match only counts the reference tools.
- Data changes: the required acts are found by content, but news moves as new articles arrive, so a reference article may age out of the window.
- The provider sometimes answers 400 for a valid request; each run is retried once, and a run that still fails is recorded as an error.

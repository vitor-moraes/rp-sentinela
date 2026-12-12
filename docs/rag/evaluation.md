# Evaluation (RAG triad)

```bash
make eval
```

This runs every question in `app/evals/questions.yaml`: retrieve, answer, then a judge model (`JUDGE_MODEL`) scores each answer from 0 to 1 on three metrics:

| Metric | Question it answers | How it is scored |
|--------|---------------------|------------------|
| **Context relevance** | Are the retrieved acts about the question? | Share of the sources (acts) the judge marks as relevant. When only one act holds the answer, a low score just means the others were noise, so read it as precision. |
| **Groundedness** | Is every claim in the answer backed by the sources? | The judge lists the answer's claims and checks each one. An honest "not found" counts as grounded. |
| **Answer relevance** | Does the answer address the question? | The judge's rating from 1 to 5, mapped to 0–1. |

It also checks, without a judge:

- `act@`: the position of the act that holds the answer among the sources (`-` means it was not retrieved).
- Abstention: unanswerable questions should get "not found", and answerable ones should not.
- **Ranking**, over answerable questions: `hit_at_1` (the expected act came first), `mrr` (mean of 1/rank, 0 when the act was not retrieved) and `acts_per_question` (how many acts the answer model got, over all questions). Context relevance alone cannot tell a better order from a shorter list; these can.

To compare search types, run `make eval mode=vector` and `make eval mode=hybrid`. Reranking is on by default; `make eval rerank=0` gives the baseline without it, and `top=` changes how many acts are kept. The report records the reranking settings. The table goes to the terminal, and the full run is saved to `app/evals/reports/<timestamp>-<mode>.json` (not committed). The file holds the sources, the answers, the scores and the judge's reasons.

**Check the judge before trusting the numbers.** Read a few results in the report and decide for yourself whether the scores make sense. This matters even more when the judge is the same model as the one answering.

To add a question, append to `questions.yaml`. Give the act that holds the answer as `expected_act` (date, title and a phrase from its text), or set `answerable: false`.

## Reranking results

Run on 2026-12-12 over the 14 questions (12 answerable), hybrid search, reranker `cohere/rerank-5-fast` over 30 candidate chunks:

| Setup | Context relevance | Groundedness | Answer relevance | Expected act found | hit@1 | MRR | Acts per question | Cost (14 questions) | Seconds per question |
|---|---|---|---|---|---|---|---|---|---|
| No rerank, `k=8` | 0.246 | 0.976 | 1.0 | 12/12 | 10/12 | 0.892 | 6.1 | US$ 0.0417 | 11.4 |
| Rerank, top 2 | 0.542 | 1.0 | 1.0 | 12/12 | 12/12 | 1.0 | 2.0 | US$ 0.0308 | 7.4 |
| Rerank, top 3 | 0.417 | 1.0 | 1.0 | 12/12 | 12/12 | 1.0 | 3.0 | US$ 0.0368 | 8.5 |
| Rerank, top 5 | 0.250 | 0.956 | 1.0 | 12/12 | 12/12 | 1.0 | 5.0 | US$ 0.0527 | 8.6 |

- Reranking put the expected act first in every question; without it, two came 2nd and 5th.
- **Top 2 drops relevant acts**: in both hortifruti questions it keeps one of the two relevant acts. Top 3 keeps every relevant act that the search without reranking found, so its higher context relevance is not bought with lost information.
- Cost goes down with reranking even after paying for the rerank calls, because the answer model reads fewer acts.

With 14 questions, a difference of one question is noise: read these as a direction, not as exact gains. Rerun the comparison when the question set grows.

## Topic classification

`make eval-topics` labels the 40 acts and 30 news articles in [app/evals/topics.yaml](../../app/evals/topics.yaml) with the topic classifier and compares the result with the reference labels. Each act is found by edition and a text match, and each article by its URL slug, so the set survives re-ingestion. Acts and articles are scored separately, since they use different prompts.

The report gives:

- **Exact match:** the share of acts whose predicted topics equal the reference set.
- **Precision and recall per topic**, and how many reference acts carry each topic.
- **Unclassified:** acts the classifier could not label.

Status: the reference labels are a draft, written from the act text. Eight are marked `review: true`. They should be checked before the score is trusted, and the score is not a benchmark until they are.

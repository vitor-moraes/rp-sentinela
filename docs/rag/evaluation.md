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

To compare search types, run `make eval mode=vector` and `make eval mode=hybrid`. The table goes to the terminal, and the full run is saved to `app/evals/reports/<timestamp>-<mode>.json` (not committed). The file holds the sources, the answers, the scores and the judge's reasons.

**Check the judge before trusting the numbers.** Read a few results in the report and decide for yourself whether the scores make sense. This matters even more when the judge is the same model as the one answering.

To add a question, append to `questions.yaml`. Give the act that holds the answer as `expected_act` (date, title and a phrase from its text), or set `answerable: false`.

---
orphan: true
---

# Expanded local generation budgets, 12 December 2026

**Decision.** Prefer G for desktop LM Studio generation when the exact loaded
instance reports at least 8,192 tokens over loopback and the expanded allowance
fits. Keep prior behavior on smaller or unverified windows, insufficient room
for the upgrade and existing automatic allowances above 8,192. MCP keeps A as
the reproducible control. Qualified retrieval remains opt-in.

This follow-up supersedes the [earlier 10% input growth gate](grounding.md).
The author prioritized usefulness given the available context. Protect authored
input and output capacity, check estimated fit with a reserve of 10% or 512
tokens, whichever is larger, and retain the other quality and median latency
checks. The 8,192 threshold is the smaller tested window. It does not establish
performance on every local model.

## Evidence capacity and interpretation

NemoMix Unleashed 12B Heretic ran 225 shuffled requests at a loaded window
of 36,864. Each profile ran each task three times at temperature 0.3 with a
64-token reply allowance. All finished normally. E uses the prior combined
rules. F increases evidence capacity. G also explains how to interpret typed
names, ended intervals, overlap and relative order.

| Expected answer present | E | F | G |
| --- | ---: | ---: | ---: |
| Five previously unanswered questions | 0/15 | 1/15 | 7/15 |
| Eight earlier pressure cases | 23/24 | 24/24 | 24/24 |
| Twelve new archive cases | 18/36 | 35/36 | 34/36 |
| All cases | 41/75 | 60/75 | 65/75 |
| Median input tokens | 597 | 862 | 916 |
| Largest input tokens | 954 | 5,405 | 5,459 |
| Median request time in seconds | 2.84 | 2.93 | 2.88 |

Archive tasks ask for the ink color directly or indirectly among 36, 96 or
180 distractor fields. On the largest archives median time went from
2.94 to 3.59 seconds (+22%). A small overall median change can hide slower
long inputs. The five questions fit under E already, so variation between
identical E and F inputs is sampling noise. The first table uses whole-term
target matching. A response can contain the target and still invent details.
See `window-targets.csv` for the individual short responses.

## Repeat of the broader evaluation

The two models each ran 144 additional requests. These reuse the previous
24 evaluation tasks and include the five diagnosed problems. Treat them as
regression checks. They are no longer an independent holdout. A and G were
shuffled within each run. These trials compare the full policies, including
automatic writing output budgets. Factual tasks used 64 tokens on NemoMix
and 1,024 on Gemma to account for the earlier reasoning cutoff. Gemma ran
with 8,192 tokens of context. Three NemoMix completions hit the limit.
All 288 are included.

| Metric | NemoMix A | NemoMix G | Gemma A | Gemma G |
| --- | ---: | ---: | ---: | ---: |
| Answers with unsupported claims | 44/72 | 21/72 | 18/72 | 4/72 |
| Unsupported claim groups | 96 | 29 | 23 | 5 |
| Mean required coverage | 45.6% | 83.4% | 74.7% | 97.6% |
| Unnecessary abstentions | 13 | 8 | 13 | 1 |
| Temporal errors | 5 | 2 | 1 | 0 |
| Writing usefulness out of 5 | 2.38 | 3.05 | 3.05 | 3.81 |
| Editing structure changes | 6/6 | 5/6 | 5/6 | 4/6 |
| Median input tokens | 244.5 | 368.5 | 255 | 370.5 |
| Median request seconds | 2.46 | 2.34 | 4.88 | 4.47 |

G met the prior thresholds for unsupported claim reduction (20% minimum),
coverage (at most 3 points lost), temporal errors (no increase), excess
abstention (at most 3 points higher), usefulness (at most 0.2 lower) and
median inference latency (at most 15% higher). Scores use the earlier
assistant review rubric with arm labels hidden, exact short-answer matching,
and a mechanical source structure check. No human review was performed.
The examples are synthetic and repetitive. Editing still needs source review.
The model trials disabled retrieval and map context. Their budgets were
checked separately in code. The byte-based estimates cannot guarantee fit
for arbitrary tokenizers. The active instance lookup returned 36,864 after
restoring the user's model. No LM Studio settings were saved.

## Reproduction

Use separate fresh folders. Load the indicated model before its run.
The configured primary was `nemomix-unleashed-12b-heretic`. The secondary
model must already be installed.

```powershell
python -m scripts.grounding_budget_benchmark artifacts/krt97/window --window 36864 --run --report
python -m scripts.grounding_budget_benchmark artifacts/krt97/confirm --window 36864 --confirm --run --report
python -m scripts.grounding_budget_benchmark artifacts/krt97/gemma --window 8192 --confirm --secondary google/gemma-4-e4b --run --report
```

For the two broader comparisons, use the earlier rating format on
`budget-blind.json`, save `budget-ratings.json` and rerun with `--report`
without `--run`. See `window-nemomix.csv` and `window-gemma.csv` for
the resulting trial scores. Seed 9712 fixes ordering. Repeated sampling
can change the answers.

---
orphan: true
---

# Generation grounding experiments, 12 December 2026

**Original decision, superseded by the [expanded budget study](window.md).** The combined policy improved factual results
on the primary model. It exceeded two adoption limits. The median input grew
28.6% and unnecessary abstentions rose 5.6 percentage points. The permitted
increases were 10% and 3 points. The bundled Condense template correction
applies independently. Applying that template now selects source-only editing.

## Held-out evidence

Each row covers the same 24 tasks and three shuffled repeats per task on
`nemomix-unleashed-12b-heretic`. The table shows responses with any unsupported
claim, mean unsupported claim groups per answer, mean fraction of required
items covered, timing errors, unnecessary abstentions, and median input tokens.

| Variant | Unsupported | Groups | Coverage | Timing | Abstained | Input |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A current | 47/72 | 1.40 | 41.7% | 7 | 11 | 244.5 |
| B operation instructions | 31/72 | 0.67 | 53.9% | 5 | 16 | 303.5 |
| C types and explicit chronology | 38/72 | 1.26 | 60.6% | 4 | 13 | 258.5 |
| D evidence selection | 37/72 | 1.21 | 54.1% | 6 | 13 | 244.5 |
| E combined | 23/72 | 0.56 | 70.6% | 3 | 15 | 314.5 |

The combined policy reduced unsupported groups by 60%. The paired difference
was −0.85 groups per answer (95% case bootstrap interval −1.32 to −0.46).
The answer-level rate fell 33.3 points (−51.4 to −13.9). Coverage rose
28.9 points (+13.2 to +45.8). The abstention difference was uncertain
(−2.8 to +16.7 points). These intervals resample 24 cases with replacement
5,000 times, preserving repeats. Reused task patterns limit generalization.

Selection changed three held-out cases. In these nine comparisons required
coverage went from 0/9 to 9/9. In the 21 identical prompts mean unsupported
groups were unchanged. Typed evidence changed 21 prompts, improving their
coverage by 21.7 points. Its three identical prompts had unchanged coverage.
Instructions and the combination changed all prompts. Validate selection on
a larger set of crowded contexts before considering it separately.

| Held-out A → E | Observed | Adoption requirement |
| --- | --- | --- |
| Unsupported groups | 1.40 → 0.56 | Reduce by at least 20% |
| Required coverage | 41.7% → 70.6% | Lose at most 3 points |
| Temporal errors | 7 → 3 | No increase |
| Excess abstention | 15.3% → 20.8% | Increase at most 3 points |
| Writing usefulness | 2.19 → 2.86 | Lose at most 0.2 out of 5 |
| Median input tokens | 244.5 → 314.5 | Increase at most 10% |
| Median inference | 2.40 s → 2.28 s | Increase at most 15% |

Median preparation time was 3.77 vs 2.47 ms and output was 20.5 vs 14 tokens.
The earlier baseline freeze and concurrent tests make latency descriptive.
Estimated precision of asserted claim groups rose from 37.7% to 72.2%.
Mean writing relevance rose from 3.19 to 3.95 and fluency from 4.05 to 4.62.
Every arm changed protected source structure in six of six editing trials.
Keep reviewing links, headings and lists even when the prose reads well.

Development used the other 48 cases. In A through E order, unsupported-answer
rates were 56.9%, 30.6%, 54.2%, 47.9% and 27.1%. Coverage was 48.1%, 55.4%,
54.9%, 51.8% and 69.6%. Across the primary runs, 37 completions hit the limit.
All were retained. No policies were tuned against held-out answers.

## Secondary model and budget check

The first `google/gemma-4-e4b` run returned 85 empty outputs among the 102
short trials. They exhausted their allowance during reasoning. All 42
writing trials completed. To avoid selecting only failed outputs, both
arms repeated **all** 102 short trials at 1,024 tokens using the original
jobs, tasks, temperature and prompts. All finished normally. The secondary
comparison combines those answers with the original 42 writing trials.
The initial short run is recorded separately as a budget failure.
Overall there were 1,326 model completions and 1,224 scored responses.

Gemma's required coverage rose from 75.7% to 97.9%. Unsupported answers
fell from 11/72 to 9/72 and neither arm had a temporal error. The difference
in unsupported answers was −2.8 points (95% interval −15.3 to +9.7).
There was no observed material secondary regression, but the interval does
not rule one out. Usefulness moved from 3.38 to 3.24. Avoid comparing
absolute performance between models given the different reasoning budgets.

## Protocol and limitations

The 72 isolated synthetic databases span keeps, stations and museums. They
share templates and some names. There are ten direction and identity tasks,
ten succession and history tasks, ten Event comparisons, eight unsupported
questions, eight under budget pressure, six custom vocabulary cases, eight
description tasks, eight editing tasks and four creative or Custom tasks.
Every third case was held out. The original [22-case study](results.md)
remains separate. Its dependency and uncertain succession cases also run
through all five policies in deterministic tests. Retrieval and spatial
context were off for these 72 cases. These results cannot justify enabling
qualified retrieval by default.

The production preparation path froze the task, subject, evidence and
parameters in local artifacts before inference. A was captured after correcting
Condense and before adding experimental policies. All five prompts per case
were checked again against the final implementation. Runs used LM Studio with
four concurrent requests, temperature 0.3, a 64-token factual budget and the
application's automatic writing allowance. Job order uses seed 9712. Model
sampling itself may vary. Each phase has a separate assignment key.

A short exact answer was checked mechanically against the fixture. Other
distinct responses were reviewed by the coding assistant with assignment
hidden. Identical replies to one case share a rating. Long passages were
screened using excerpts and selected follow-up checks. Grouped claim counts
are approximate, especially for long invented passages. They count related
details together, including invented titles, affiliations, geography and
motives. Correctly qualified unknowns earn coverage without asserting facts.
A requested decoration presented as a proposal is allowed. Attributing an
invented rumor to unnamed witnesses still adds a claim. Timing errors count
incorrect historical or Event assertions. Excess abstention counts unknown answers to questions supported by the
fixture, including when the selected prompt omitted the needed fact. It
measures end-to-end availability, so a cautious model can still incur this
penalty. Editing coverage includes an automatic structure item
from `assess_candidate`. Usefulness, task relevance and fluency use 1–5
ratings, from unusable to ready to use. No human ratings have been collected.
The separate 30-output review template has blank ratings. Give reviewers
only that template and keep the assignment key separate.

## Reproduction

Use an empty local output folder and the installed local models. The commands
below use the configured primary model. The first two commands can also be
run on the current checkout to reproduce all arms together.

```powershell
python -m scripts.grounding_benchmark artifacts/krt97/replay baseline
python -m scripts.grounding_benchmark artifacts/krt97/replay freeze
python -m scripts.grounding_benchmark artifacts/krt97/replay dev
python -m scripts.grounding_benchmark artifacts/krt97/replay heldout
python -m scripts.grounding_benchmark artifacts/krt97/replay secondary --secondary google/gemma-4-e4b
python -m scripts.grounding_benchmark artifacts/krt97/replay extended --secondary google/gemma-4-e4b
```

For each of `dev`, `heldout` and `secondary`, run
`python -m scripts.grounding_scores artifacts/krt97/replay PHASE`. Review
the phase's blind JSON before opening the key. Write a JSON object in
`PHASE-ratings.json` mapping zero-based blind row numbers to score strings
for unscored answers. The first three digits are required items covered
(excluding structure), supported groups and unsupported groups. Count up to
nine groups per category. For writing, append the three quality digits.
Append `a` for excessive abstention and `t` for a temporal error when applicable.
Then run `python -m scripts.grounding_scores artifacts/krt97/replay report`.
The accompanying `grounding-scores.csv` contains per-trial results and
`review-template.csv` contains the 30 blinded examples. The original local directory is `artifacts/krt97/paired`. Keep the blank
review template separate from completed reviews.

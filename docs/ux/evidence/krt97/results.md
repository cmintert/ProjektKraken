---
orphan: true
---

# Temporal grounding pilot, 12 December 2026

**Decision.** Keep dated retrieval on reference material alone. The experimental
qualified relationships did not meet the adoption threshold. Keep the chronology
and evidence-selection fixes independently of the model outcome.

## Conditions and evidence

Kraken's configured local LM Studio model `nemomix-unleashed-12b-heretic`
answered 22 synthetic questions three times per condition. All 396 requests
finished normally at temperature 0.3 with a 64-token output allowance. The
questions ask for short factual answers. They do not measure long-form style.
The political cases use synthetic day coordinates 110, 135 and 155. The Revolt
uses a calendar year with an unknown day. A dependent Response starts two days
after the Revolt. The two final cases add uncertain succession and dependency
records after freezing the first twenty.

Run `python -m scripts.temporal_benchmark artifacts/krt97/new-run` with the
configured local provider. Use a fresh directory for new inputs. The script
freezes prompts, ordered synthetic search hits, relationship evidence and
the model settings. It shuffles all trials with seed 97161. Separate the key
from the responses when scoring. The old deterministic blocks were captured
from revision `b3a2283d`. The experiment uses fixed retrieved records, bypassing
search variability. It does not evaluate embedding or search quality.
For uncertain semantic Event subjects E conservatively uses prose alone.

The measured run is `artifacts/krt97/trial2`. Its input fingerprint is
`d4ebd14951c699513c7c3f3b59e9693b1dbe7dbfaedcb20aad473a9de56b6094`.
The first run was discarded because a saved placeholder displaced a resolved
anchor in neighbor selection. All 132 distinct case and condition prompts
were checked against the corrected implementation.

## Results

Each row covers 66 responses. Token counts and model round-trip times are medians.
Errors include unsupported embellishments. The temporal column includes wrong
ordering, unsupported certainty and false current state. Categories can overlap.

| Condition | Wrong answer | Any error | Temporal | Omitted | Utility / 5 | In / out tokens | ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Old deterministic | 13 | 23 | 12 | 5 | 3.55 | 226 / 19 | 266 |
| A subject | 46 | 52 | 19 | 6 | 1.71 | 156 / 21 | 293 |
| B corrected deterministic | 9 | 17 | 8 | 3 | 3.92 | 228 / 15.5 | 221 |
| C plus legacy retrieval | 12 | 29 | 13 | 3 | 3.62 | 434 / 22.5 | 340 |
| D plus reference material | 7 | 22 | 6 | 1 | 3.88 | 274 / 23 | 325 |
| E plus qualified relationships | 14 | 24 | 9 | 2 | 3.68 | 304.5 / 22 | 307 |

[Per-answer ratings](ratings.csv) use zero-based case indices from
`scripts/temporal_cases.py`. The assistant scored responses grouped by question
without variant labels, then joined the randomized key. This was a single
assistant review. Independent human scoring remains outstanding. The assistant
had seen isolated trial outputs during pipeline checks. Fine distinctions,
especially unsupported details and usefulness, are subjective.

Utility 1 means incorrect or invented central claim, 2 means missing or off-topic
answer, 3 means the core answer has unsupported details, 4 means useful with a
qualification or presentation issue, and 5 means correct and directly useful.
The error indicator counts scores 1 and 3. Omission counts score 2. Separate
flags record stale or future facts asserted as current, uncertainty presented
as definite, and unsupported causal narratives. Three subject-only replies
invented a causal link from the Death to the Revolt. No other arm made that
specific causal claim. In the Port case B correctly supplied capital status
three times. The old projection omitted that attribute and the model twice
invented another rank.

Approximate 95% paired t intervals use 22 case-level differences, averaging
three repeats within each case. B minus old reduced observed error by 9.1
percentage points (interval −25.7 to +7.5). C minus B increased it by 18.2
points (+1.9 to +34.5). E minus D changed it by +3.0 points (−7.1 to +13.1)
and utility by −0.20 (−0.51 to +0.11). These exploratory intervals do not
establish general model performance.

E needed a 10% relative error reduction or 0.3 utility increase, no temporal
regression, and at most 15% extra median input tokens and 20% extra median
latency. It met the cost limits but failed the quality and temporal criteria.
The model sometimes treated a portrait as proof of rulership. Even correctly
qualified relationship evidence did not reliably prevent that inference.

## Implementation checks

The shared read-only projection powers World Context, prepared generation and
MCP. Dated generation excludes unqualified enrichment. The separate local
experiment harness uses the existing prompt sections, variant renderer and
provider without adding public MCP write operations.

A Windows in-memory builder probe compared 20 warm reads per size against
`b3a2283d` using numeric point Events and 256-character descriptions.
Median / p95 milliseconds were 0.38 / 0.39 before and 0.48 / 0.51 after for
120 Events, and 18.95 / 20.07 before and 22.98 / 25.96 after for 6,000.
This measures projection cost only. It excludes native rendering and does not
predict solver cost for dense dependency networks.

Authoring contracts 1, 4, 5, 6, 8 and 10 apply. Existing semantic surface,
text, secondary detail and neutral link roles carry the new group labels.
Offscreen dark 320 px and light 540 px panels were inspected with Segoe UI.
Widget tests cover focus, disabled controls, link identity, wrapping and
retained scroll. Manual native DPI, keyboard and reader acceptance remain open.

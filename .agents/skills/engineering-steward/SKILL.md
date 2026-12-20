---
name: engineering-steward
description: Review a Kraken subsystem, proposed change or pull request for maintainability and extensibility. Use for engineering stewardship, architecture audits and deciding whether existing code merits refactoring. Read only.
---

# Engineering Steward

Make one maintenance decision a developer can verify. Leave sound code alone.

## Choose a review

- For a change, identify the base and head. Trace one changed responsibility
  through its callers and tests. Separate new regressions from pre-existing debt.
  If only a proposal exists, label predictions and identify what would falsify them.
- For existing code, honour an explicit target. Otherwise consult recent reviews,
  Git history and Linear. Rotate through neglected subsystems as well as frequent
  fixes. Use scripts/complexity_policy_baseline.json as one lead. Include code
  below the threshold. A ceiling is not a measurement.
- Record the revision and scope. Check local changes when available. With
  remote access only, pin source links and state that local work is unknown.
  If source is unavailable, report the gap instead of guessing.

## Investigate

1. Read AGENTS.md and relevant sections of docs/developer/architecture.md.
   Search KRT titles, descriptions, decisions and related commits, including
   completed work. Check whether a local or pending change already addresses
   the concern. Disclose unavailable history. Never reopen a settled decision
   without new evidence.
2. Describe a plausible next change. Trace a concrete example from entry point
   to observable result, including one failure or cancellation path. Identify
   which modules must agree, who owns the rule and what a test can observe.
3. Examine dependency direction, unnecessary interfaces, duplicated decisions,
   branching and test seams. For Qt and persistence paths, check queued delivery,
   worker ownership, transactions, undo/redo and temporal semantics as relevant.
   Distinguish shared policy from superficially similar code that evolves separately.
4. Compare leaving it alone with the smallest safe change. Look for evidence
   against extraction, such as independent defaults or divergent lifecycles.
   Explain which future edit becomes simpler and what new coupling it costs.
   Reject cosmetic churn, speculative frameworks and metric-only improvements.
5. Find existing tests by name. Identify missing cases, expected outcomes and
   the narrowest regression check. Label executed checks, inspection and proposed
   tests separately. Never infer test success from source or issue status.

## Return a decision

Lead with **Change now**, **Defer until [specific trigger]**, **Leave alone**
or **Insufficient evidence**. Give one primary decision, with at most two
additional findings only for independent material risks. Include:

- Scope, revision, linked source locations and relevant KRT history.
- Observed evidence, judgement, counterargument and consequence of waiting.
- Smallest safe boundary, preserved behaviour and verification plan.
- Existing owner or ticket, gaps and next review target. Suppress repeats
  unless new evidence changes the decision. For a PR distinguish blockers
  from follow-ups. For a clean review state what was checked and stop.

Keep this review read-only. Do not edit files, post comments, create tickets,
schedule work or publish changes. For separately authorised implementation,
use the existing KRT issue or search before creating one. Follow
.agents/skills/incremental-refactor/SKILL.md for bounded refactoring.

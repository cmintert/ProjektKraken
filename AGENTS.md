# AGENTS.md
## Project Snapshot
- ProjektKraken is a PySide6 desktop worldbuilding app with timeline-first UX and portable world folders.
- On Windows, launch with `start-kraken.cmd` for the environment preflight. The
  cross-platform entry point is `python -m src.app.main` (`src/app/main.py` is a
  shim; real startup is in `src/app/entry.py`).

## Architecture To Preserve
- Respect one-way dependencies: `src/app` -> `src/gui` -> `src/commands` -> `src/services` -> `src/core`.
- Keep UI dumb: widgets in `src/gui/**` render state and emit signals, but do not run business logic or SQL.
- Mutation path is coordinator-driven: widget signal -> `EditorCoordinator` -> command -> `CommandCoordinator` -> `DatabaseWorker.run_command()` -> `BaseCommand.execute(db_service)`.
- `AppCoordinator` (`src/app/coordinators/app_coordinator.py`) is the facade for cross-feature orchestration.

## Threading Rules (Critical)
- `DatabaseService` is owned by the worker thread (`src/services/worker.py`); never access it from the Qt main thread.
- Use queued cross-thread delivery only: `Qt.ConnectionType.QueuedConnection` / `QMetaObject.invokeMethod(..., QueuedConnection)`.
- Pass serializable snapshots across boundaries (see `history_changed` snapshot dicts in `src/app/command_coordinator.py`).
- Preserve undo/redo overlap guards in `src/app/command_coordinator.py` when changing command flow.

## Data And Storage
- Each world lives under `worlds/<World Name>/` with `world.json`, `<World Name>.kraken`, and `assets/`.
- IDs are `str(uuid.uuid4())`; timestamps are `float`; lore time is float days (`1.0 == 1 day`).
- Core models stay as dataclasses with `to_dict()` / `from_dict()` (example: `src/core/events.py`).
- DB pattern is strict columns plus JSON attributes (see `src/services/db_service.py`).

## UI, Commands, And Style Conventions
- Use `StyleHelper` + `ThemeManager().get_theme()` for styling; do not hardcode widget colors.
- Load/recolor SVGs with `src/gui/utils/icon_loader.py` (`currentColor` replacement pattern).
- Commands follow `BaseCommand`: no service in `__init__`, implement `execute(self, db_service)` and `undo(self, db_service)`.
- Prefer `BaseCommand._assign_tags(...)` / `_sync_tags(...)` over manual tag sync loops.
- Use `Signal` from `PySide6.QtCore`, fully qualified enums, and `logging` (never `print()`).
- Ruff/mypy conventions are enforced: annotations in non-test code, 88-char lines, double quotes, stdlib/third-party/local import order.

## Build, Test, And CI Workflow
- App: `start-kraken.cmd` on Windows or `python -m src.app.main`; environment:
  `python launcher.py --check`. Focused tests: `pytest -m smoke -q`,
  `pytest -m ci_fast -q`; never use `not slow` as a fast-suite selector.
- Install both Git hooks once per clone (see `docs/developer/development.md`).
  `python -m scripts.preflight push` runs complete local gates before pushing;
  `python -m scripts.preflight release` runs full regression with coverage,
  followed by actual Windows package verification. Remote push CI is small.
- On Windows GUI tests, set `$env:QT_QPA_PLATFORM = "offscreen"` before pytest.
- Quality checks: `python -m ruff check`, `python -m mypy src`.
- Mypy is repository-wide and must be clean before pushing. Use a narrow
  `# type: ignore[code]` only for a verified third-party stub/runtime mismatch,
  with an explanatory comment. See `docs/internal/contributing.md`.
- Reuse `tests/conftest.py` fixtures (`qapp`, `db_service`, `init_theme_manager`); avoid ad-hoc Qt/DB fixture copies.
- Watch for test pitfalls: shared `MockQSettings._storage`, teardown validity checks (`shiboken6.isValid(...)`), and debounce/timer-driven UI behavior.

## Development Tracking
- Use the connected ProjektKraken Linear workspace as the shared task list.
  Search for an existing `KRT` issue before creating one for a substantial
  feature, bug, or planned investigation. Small fixes and housekeeping need no
  issue. In plan-only conversations, create an issue only for a durable follow-up.
- Put actionable work in a fitting Linear project, or leave it in the Kraken
  Team backlog if none fits. Move its issue to In Progress when work begins.
  Keep uncommitted implementation work open. Mark it Done only after the
  intended work is verified and committed; for research, mark it Done when
  findings are recorded and delivered.
- Keep code, commits, CI, tags, and releases in GitHub. Reference the `KRT`
  issue in a related commit as described in `.agents/skills/commit/SKILL.md`.

## Product Strategy and Workstream Governance
- Linear is authoritative for the current primary milestone, issue priorities,
  and work status. Strategic product decisions belong in the approved strategy
  record; do not duplicate a changing roadmap in this repository.
- Prefer evidence of creator friction and meaningful workflow outcomes over
  feature count. Reuse the authoring benchmark and existing acceptance criteria.
- Secondary initiatives may proceed only when they do not jeopardize the primary
  milestone. Changes that expand scope require explicit reconsideration of
  milestone scope and target date; a backlog entry alone does not authorize work.
- Use In Progress for active work, including active investigations or pilots.
  Return inactive implementation or verification-only waiting work to Backlog,
  preserving implementation evidence, priorities, and acceptance criteria.
- Apply risk-proportionate review; ordinary and high-risk changes require
  independent review. Founder approval is required for product direction, major
  architecture, security-sensitive changes, and releases. Existing repository
  quality gates and explicit push authorization remain in force.
- Work management across Notion, Linear and GitHub follows the approved
  [work management protocol](https://app.notion.com/p/44582905d39e81198e87ecdb24f7d237)
  (private Notion page). If you cannot open it, say so instead of guessing.

## Read First
- `README.md`, `.github/copilot-instructions.md`,
  `docs/developer/architecture.md` (summary) and the relevant sections of
  `docs/internal/architecture.md` (full detail)
- `src/app/worker_manager.py`, `src/app/connection_manager.py`, `src/app/coordinators/`
- `src/commands/base_command.py`, `src/services/worker.py`, `tests/conftest.py`

## Project Skills

- Documentation follows `docs/internal/documentation.md`: choose a primary
  Diátaxis purpose, verify operational claims, preserve contextual Help IDs and
  anchors, and record rendered and human review separately. Use the linked review
  and reader-testing forms; build success is not reader-performance evidence.
- `docs/developer/` is the published summary: approved pages only, at most 1,000
  words each, no issue numbers. Write technical detail, decisions and evidence in
  `docs/internal/`. Change a summary only when the overall picture changes, and
  tell the user when you do. Run `python -m scripts.check_public_docs`.
- For a read-only maintainability review of existing code or a proposed change,
  use `.agents/skills/engineering-steward/SKILL.md` before deciding to refactor.
- For local implementation of one explicitly selected Linear issue, use
  `.agents/skills/engineering-implementation/SKILL.md`. A review or backlog
  entry alone never authorises implementation.
- For bounded architecture refactoring or executable edits to reviewed C901
  hotspots, use `.agents/skills/incremental-refactor/SKILL.md`. Run
  `python -m scripts.check_complexity_policy`; touched hotspots must strictly
  improve and their ceilings must decrease. Moves retain the allowance ID.

- All new or modified UI presentation must follow
  `docs/ux/visual-interaction-vocabulary.md` (matching Linear document is
  authoritative), including surfaces outside Entity/Event. Use semantic theme
  roles and shared StyleHelper controls; no local colors or ad-hoc variants.
  Run `python -m scripts.check_visual_policy`. Plans/change descriptions identify
  roles, contract numbers, disabled/focus/theme/narrow evidence and preserved
  context. Review semantic meaning as well as token ownership. Legacy exact
  exceptions expire on the next function/method or stylesheet touch: unify or
  correct that presentation path. CI compares the change baseline. Explain exception
  changes; never regenerate the baseline to silence CI.

- Authoring UI changes must follow `docs/ux/authoring-contract.md` (the Linear
  document is authoritative). Identify relevant contract numbers, visible routes,
  keyboard ownership, context preservation, and justified exceptions. Consult
  `docs/ux/authoring-interaction-audit.md` and the 20-task benchmark before changing
  interaction conventions. Deliberate rule changes update Linear and the repository
  counterpart together; preserve advanced semantics and use shared presentation.

- `.agents/skills/` is the canonical home for ProjektKraken-specific Codex
  workflows. Keep project-only skills there rather than installing global copies.
- Agents that do not auto-discover `.agents/skills/` must check the `description`
  of each `.agents/skills/*/SKILL.md` before starting a task, and read and follow
  any that match.

## Strangler Migration Guardrails

`src/app/map_handler.py`, `src/services/worker.py`,
`src/app/connection_manager.py`, `src/app/main_window.py`, and
`src/services/db_service.py` are transitional architectural choke points. Do
not add a new feature responsibility to them. Bug fixes and small changes to an
existing responsibility are allowed.

- Put new capabilities in feature-specific controllers, coordinators, services,
  repositories, or domain models. Prefer a suitable repository/service over a
  new feature-specific `DatabaseService` method.
- Do not turn every new asynchronous/domain operation into a `DatabaseWorker`
  slot, every cross-feature signal into `ConnectionManager` wiring, or feature
  logic into `MainWindow`.
- When work in a choke point is substantial, first consider extracting the
  touched capability and leaving a delegating compatibility method behind.
- Prefer explicit, narrow dependencies over passing `MainWindow` or another
  large application object into a feature component. Do not add a dependency-
  injection framework.

Preferred direction:

```text
UI
  -> feature-specific controller/coordinator
  -> application/domain service
  -> repository/domain model
```

Qt threading and signal plumbing are infrastructure concerns; they do not
define feature boundaries. This is a strangler migration: existing choke points
may remain facades, extracted components may initially be called through them,
and new behavior should increasingly bypass them. Move old behavior when its
capability next needs substantial modification; no immediate reorganization is
required.


# Phase 2 — Editing prose through the source document

[KRT-200](https://linear.app/projektkraken/issue/KRT-200/phase-2-project-and-edit-markdown-prose-headings-emphasis-and)
builds on the [Phase 1 foundation](../krt199/phase-1.md). The experiment now
classifies input and applies real Qt key events to a revisioned document.
It is isolated from the Entity and Event inspectors. Users retain the current
editor, including its visual tables, completion and navigation behavior.

## What changed

The [projection](../../../../src/core/markdown_prose.py) uses the profile
parser's inline offsets to associate text with its original spelling, heading
level, emphasis and WikiLink identity. The old cursor mapper has no role in
positioning these runs. Each view has its own UTF-16 index. Source view maps
Qt line boundaries back to original line endings, including CRLF.

The [session](../../../../src/core/prose_session.py) translates input into
source replacements. A formatting operation can inspect the candidate
revision before publication. Failed validation preserves the prior source and
redo branch. Editing an implicit WikiLink label creates an alias so its original
target survives. A name repeated in the same paragraph retains its own range.

Only ASCII letters inserted after a letter within a plain alphabetic line,
inside a word or at the end of the run, qualify for the local path. It updates
the current range and shifts later source and visual positions, including link
spans. Other edits rebuild the projection. A full rebuild can still be expensive.
Unsupported structures open in editable Source. A replacement spanning different
styles is rejected before mutation, with a signal for the host to explain the
Source route. Plain paragraph breaks can be inserted and joined directly.

## Interaction evidence

The [Qt adapter](../../../../src/gui/widgets/prose_adapter.py) is a test host
integration point. No new production route or interaction convention was
introduced. The existing Headings, Bold, Italic, Format and View controls
remain the intended visible routes when integration begins. The host must
connect presentation changes and rejected edits to visible mode feedback.

- **Contracts 2 and 3.** Ctrl+B and Ctrl+I operate on selected prose.
  Ctrl+0 through Ctrl+3 change the current line. Enter starts a paragraph.
  Tab remains assigned to focus traversal. The adapter exposes a link command
  for an already chosen target. It does not own the picker.
- **Contracts 5, 6 and 9.** Reversed selections, emoji, Rich/Source switches,
  explicit mode choice, fallback recovery, Ctrl+Z and Ctrl+Y were exercised.
  Automatic fallback and a deliberate switch to Source have distinct undo
  behavior. Each accepted key is currently a separate history entry.
- **Shared presentation.** The adapter reuses EditorTypography and the
  WikiPresentationHighlighter with the host's identity resolver. The 268-pixel
  offscreen view retained selection and the Entity tooltip through light and
  dark theme changes. Tests checked focus, Tab ownership, disabled input and
  the active link_entity role. No new colors or controls were added.

Real key sequences exposed an alias-boundary error after replacing a selection.
Continuation letters now stay in the edited label. A second discrepancy came
from an empty final paragraph inheriting insertion formatting after a view
switch. Assigning its block character format made repeated projections agree.

## Timing and checks

Windows, Python 3.13.14, Qt 6.10.1, offscreen, 2026-12-12. Eleven letters
were typed inside the first plain sentence of each document. Headings,
emoji, emphasis and WikiLinks followed or surrounded it. Each key avoided
parsing during the timed interval. Outside that interval the test compared
all mapped runs with a fresh projection, switched through Source and back,
and compared Qt HTML and caret position. Each row is a median.

| Initial characters | Qt key, classification and local update |
| ---: | ---: |
| 74 | 0.100 ms |
| 1,480 | 0.312 ms |
| 7,400 | 1.170 ms |

These are synthetic hidden-widget measurements. They exclude paint, persistence
and full rebuilds. Phase 1 used different documents and a known caret.
The results do not establish an end-to-end speedup.

The combined run passed 288 cases, including 44 new unit and adapter cases
and three new timing cases. To reproduce the new cases from the repository root
in PowerShell, run the following command with the project interpreter.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/unit/test_markdown_prose.py tests/unit/test_prose_adapter.py tests/manual/krt200_typing.py -o junit_family=legacy --junitxml=artifacts/krt200-prose.xml
```

## Remaining boundaries

The adapter covers a bounded prose subset. Formatting requires a selection
within one mapped run, and changing a link's formatting requires the full
label. Lists, quotes, ordinary links, code and tables stay in Source here.
Simple synthetic IME preedit and commit passed. Complex replacement ranges,
native IME sessions, clipboard variants, drag and drop, screen readers and
human visual acceptance remain open. No authoring benchmark, database
lifecycle or release acceptance is claimed. Keep the existing inspector
until the [release gate](../../../developer/wiki-editor-beta-release-gate.md)
and production integration checks are met.

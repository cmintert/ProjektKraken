# Phase 5 — Source-first descriptions in the inspectors

[KRT-203](https://linear.app/projektkraken/issue/KRT-203/phase-5-integrate-source-first-markdown-with-entity-and-event)
connects the [Phase 4 adapter](../krt202/phase-4.md) to Entity and Event
descriptions. Summaries and relation forms keep their existing behavior.

## Editing and saving

The [description adapter](../../../../src/gui/widgets/description_prose.py)
shares the live writing surface with Contents, spell checking and Focus.
The [Markdown document](../../../../src/core/markdown_document.py) owns
undo and redo. Consecutive typing can share an undo step while each revision
still reaches the inspector. Switching views does not create an edit.
Loading another record starts a separate history even when the text matches.
Acknowledging the same text on the same record keeps the selection and history.

The existing coordinator receives Markdown from the current revision. The
database format, worker ownership, command path and timing rules are unchanged.

## Authoring checks

- **Contracts 2, 3 and 7** — The existing Edit, Insert, Format and View menus
  retain their roles. Enter continues a list or quote. Inside a table Tab and
  Shift+Tab traverse cells. Outside tables they retain focus navigation.
- **Contracts 5 and 6** — The existing Source banner, inline notice, theme
  roles and disabled actions remain in use. Offscreen checks exercise a
  360-pixel writing surface and read-only view switching.
- **Contracts 8 and 9** — KA-04 and KA-20 checks include guarded link return,
  Focus, reverse selections, Source fallback and save acknowledgement.
  The autosave test edits mixed content in both inspectors, captures the
  actual coordinator command, executes it against a fixture database and
  verifies exact CRLF text, undo, reload and isolation between records.

## Reproduction and limits

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/unit/test_description_prose.py tests/integration/test_wiki_link_return.py tests/unit/test_desc_cursor_autosave.py tests/unit/test_focus_writing.py
```

Across the focused Windows offscreen runs, 652 distinct editor and integration
cases passed. One case was skipped because temporal read-only mode applies
only to Entities. The 223-case rerun covered all 14 original failures,
including repeated blank paragraphs and the change in undo ownership.
The temporal checkpoint suite also exercised the autosave timer with a
second edit arriving before acknowledgement.

All 29 Help checks passed. Inspection coverage, offline Help generation,
schema verification and the strict Sphinx build passed. Both generated pages
contained the updated writing instructions at the existing destination.
An offscreen Qt text browser showed the offline page without horizontal
scrolling at widths of 400 and 840 pixels.

The integration fixture invokes the autosave callback and substitutes a test
worker. It does not measure live worker scheduling or debounce latency.
Cross-format edits can require Source. Rich emphasis needs a representable
span. Complex IME replacements remain outside the adapter's tested input
support. Native Windows DPI, live LanguageTool, human writing and
[reader review](../../../developer/documentation-review.md) remain pending.

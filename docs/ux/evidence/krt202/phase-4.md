# Phase 4 — Visual Markdown tables

[KRT-202](https://linear.app/projektkraken/issue/KRT-202/phase-4-integrate-visual-gfm-tables-into-source-first-markdown-editing)
extends the [Phase 3 adapter](../krt201/phase-3.md). The Entity and Event
inspectors still use the existing editor. The Markdown profile and storage
format are unchanged.

## What survives an edit

The [table model](../../../../src/core/prose_tables.py) maps parser rows to
source fields by position. Empty cells and repeated labels keep distinct
positions. The [commands](../../../../src/core/prose_table_commands.py)
reuse original fields, including escaped pipes, WikiLink targets, padding
and line endings. Alignment changes only the active delimiter. Clearing
an outer field can add an edge pipe to preserve the empty column. Undo
restores the original source and selection.

Rich supports rectangular top-level GFM tables. Nested tables and rows
with missing or excess fields open in Source. Use Source for edits across
formatting boundaries. Cell input flattens pasted line breaks and tabs to
spaces. Merged cells and multiline blocks have no visual editing model.

## Interaction checks

The authoring audit tasks KA-04 and KA-20 inform these checks.

- **Contracts 2, 3 and 7.** The opt-in [menus](../../../../src/gui/widgets/prose_table_menu.py)
  provide Insert → Table and Format → Strikethrough. Table edits require
  editable Rich content. Tab and Shift+Tab traverse cells. Enter moves
  down. Boundary navigation leaves the frame without creating a row.
  The workspace navigation flag follows the caret.
- **Contracts 5 and 6.** The [Qt view](../../../../src/gui/widgets/prose_table_view.py)
  uses native table cells, a semantic secondary border and header emphasis.
  Offscreen checks cover light and dark themes, narrow layout at 268 pixels,
  read-only actions and Source mode.
- **Contracts 8 and 9.** Tests cover reverse selection, Unicode, duplicate
  labels, adjacent prose, undo and redo. An Entity command saved a synthetic
  description to the test database. A fresh adapter reopened the saved
  text and command undo restored the original description.

## Reproduction

Run the table cases from the repository root in PowerShell.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/unit/test_prose_tables.py tests/unit/test_prose_table_qt.py
```

All 38 table cases passed on Windows with PySide6 6.10.1. The combined
Phase 0–4 Markdown and editor selection passed all 372 cases, including
these 38. Worker autosave, native inspector focus, DPI and human usability
remain unverified until production integration.

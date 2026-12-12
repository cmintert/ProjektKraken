# Phase 3 — Editing Markdown structures

[KRT-201](https://linear.app/projektkraken/issue/KRT-201/phase-3-edit-lists-blockquotes-ordinary-links-and-inline-code-in)
extends the [Phase 2 adapter](../krt200/phase-2.md) in isolation. Entity and
Event inspectors still use the existing production editor. No public controls,
storage format or Markdown profile rules changed.

## What the adapter can edit

| Structure | Supported behavior | Limits |
| --- | --- | --- |
| Lists | Bullets, ordered starts and suffixes, nested items, continuations, split, exit, indentation and promotion | Move one subtree at a time. Promote later siblings first to avoid changing their parent. |
| Quotes | Nested depth, literal text edits, continuation on Enter and one-level exit on an empty row | Structural commands require explicit quote markers. Use Source for combined list and quote edits. |
| Ordinary links | Create, relabel, change destination or unlink. Preserve existing titles and spacing. | One literal label and a destination allowed by the shared URL policy. No navigation or network access. |
| Inline code | Add or remove delimiters and edit literal characters, including backticks. WikiLink examples stay literal. | One line. A toggle that would reinterpret the visible content is rejected. |

The [block model](../../../../src/core/prose_blocks.py) uses parser line maps
and group identities. Empty items receive an explicit caret position.
Continuation paragraphs do not advance a list counter. The
[structural commands](../../../../src/core/prose_structure.py) reparse the
candidate source before accepting a new container. An ordered item starting
above one can require a separating blank line to nest under a paragraph.
The adapter preserves the starting number and inserts that separator with
the local newline spelling. Promotion retains blank lines. Undo restores
the exact earlier source.

The [inline model](../../../../src/core/prose_inline.py) uses markdown-it's
link boundary and destination parser. It retains the spelling around a URL
and computes code delimiters long enough for literal backticks. A completed
link can return to Rich after automatic fallback while typing a URL. An
explicitly selected Source view stays in Source.

## Interaction and checks

- **Contracts 2, 3 and 7.** Enter continues or exits the current structure.
  Ctrl+] and Ctrl+[ demote and promote list items on the isolated surface.
  Tab and Shift+Tab retain focus traversal. The block, link and code commands
  are available to a host. Visible Format and Insert routes still belong to
  production integration. No new shortcut-only workflow ships here.
- **Contracts 5, 6 and 9.** Directional selection, source/view transitions,
  CRLF, repeated labels, stable WikiLink IDs and keyboard undo/redo were
  exercised. Unrepresentable documents retain editable Source. Unsupported
  gestures can emit a rejection without publishing a revision.
- **Visual vocabulary.** The [Qt formatter](../../../../src/gui/widgets/prose_format.py)
  uses native lists, quote depth and indentation, the system fixed font for
  code, shared editor typography and the existing highlighter. Ordinary links
  use link_neutral and expose the URL. WikiLinks use the host resolver.
  Tests checked formatting metadata in a 268-pixel view, including light and
  dark themes. Phase 2 disabled-input and focus checks also ran. There was no
  human visual, screen reader or native Windows acceptance session.

## Reproduce

Windows, Python 3.13.14 and Qt 6.10.1, offscreen, 2026-12-12. The combined
run passed 334 tests, including 46 new structural cases. Four simple Phase 2
Source-only fixtures now have positive Rich coverage. More complex variants
retain their fallback assertions. Run the new cases from the repository root.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/unit/test_prose_structure.py tests/unit/test_prose_structure_qt.py
```

Edits inside structures rebuild the projection. No structural typing latency
target was measured. Tables remain in Source in this adapter pending Phase 4.
Production save, navigation, export, native input and reader acceptance remain
separate from these tests.

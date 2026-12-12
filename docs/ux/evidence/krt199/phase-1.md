# Phase 1 — Markdown document foundation

[KRT-199](https://linear.app/projektkraken/issue/KRT-199/phase-1-build-the-source-first-markdown-document-foundation)
builds on the [Phase 0 findings](../krt198/phase-0.md). This is engineering
evidence for the next editor prototype. Existing authoring surfaces, storage,
autosave and application undo remain unchanged.

## Editing contract

The [document](../../../../src/core/markdown_document.py) owns exact source
for one editing session. Pass the revision used to derive the edit. A revision
from another session or an earlier undo cycle is stale even when the source
matches. Every successful content change, undo and redo creates a new revision.

One gesture supplies ordered, disjoint half-open replacements in the original
Python string and directional selections before and after the gesture. Equal
insertion points follow input order. The caller owns caret movement between
edits and groups gestures. Unchanged text preserves the revision and redo
branch. History retains up to 256 transactions by default, configurable per
document. The bound counts transactions, not bytes. Each splice still builds
a new Python string.

Source and projected text need separate UTF-16 indexes. Conversion rejects
split surrogate pairs. It does not interpret grapheme boundaries or adjust for
Qt newline normalization. The revision lazily caches a position-aware parse.
Treat the parser's mutable tokens as read-only. Inline ranges address raw
token content and require an exact, contiguous source slice. Normalized
line breaks and gaps such as an escaped table pipe require explicit handling.
The experimental adapter still matches simple child text within a token.
It cannot derive arbitrary visual selections from these offsets alone.

## Evidence

Windows, Python 3.13.14, Qt 6.10.1, offscreen, 2026-12-12. The 158 passing
cases include 19 new unit cases, 39 explicit probe cases and 100 existing
regressions. A seeded test compared 100 batches of four replacements against
reverse string slicing and replayed the resulting history in both directions.
Opening a code fence at the beginning invalidated links later in the document.
The unchanged Phase 0 snapshot strategy and the new document both exercised
the same Qt input cases. Synthetic composition and Source fallback retain
the limitations documented in Phase 0.

### Ordinary typing experiment

Each row uses eleven ASCII insertions inside an existing word in the final
paragraph. Values are median milliseconds. The local path includes an offscreen
Qt key event and an edit at a known source caret. The independent rebuild
uses the updated revision's parser, renderer, a second QTextEdit and fixture
mapping. After every key the experiment compared Qt HTML, caret and WikiLink
targets. The comparisons are outside the timed intervals.

| Initial characters | Local edit | Fresh projection |
| ---: | ---: | ---: |
| 272 | 0.044 | 2.276 |
| 2,720 | 0.111 | 10.932 |
| 13,600 | 0.571 | 49.773 |

These are different operations. The experiment preselected a safe position
and did not measure classifying the edit, updating general mappings, visible
rendering or saving. Phase 2 should validate that classification, especially
when typing changes delimiters, link recognition or paragraph structure.
Retain a fresh projection as a comparison and a lossless Source route for
unsupported content. No native UX or human acceptance is claimed.

## Reproduce

From the repository root in PowerShell, run the focused suite. The XML
properties include the control, rebuild timings and local edit timings.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/manual/krt198_projection.py tests/unit/test_markdown_document.py tests/unit/test_markdown_content.py tests/unit/test_markdown_wikilink_occurrences.py tests/unit/test_wiki_tables.py tests/unit/test_wiki_ast.py tests/unit/test_wiki_markdown_grammar.py -o junit_family=legacy --junitxml=artifacts/krt199.xml
```

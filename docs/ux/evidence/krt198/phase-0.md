# KRT-198 — Can native Qt edit a source-owned Markdown document?

Research decision, 2026-12-12. Local main at `d7f34c6e`, Windows, Python 3.13.14,
PySide6 and Qt 6.10.1, offscreen. [Linear investigation](https://linear.app/projektkraken/issue/KRT-198/phase-0-validate-source-first-markdown-editing-in-native-qt).

**Proceed with a bounded document foundation. Keep the existing editor in
production.** QTextEdit can display the mixed document and supply usable edit
events. A full rebuild per key costs too much for longer descriptions, and
Qt change ranges alone cannot determine author intent. No evidence here
requires replacing native text layout or changing Markdown Profile v1.

## What the experiment established

The [explicit pytest probe](../../../../tests/manual/krt198_projection.py)
uses synthetic data. The control edits a production WikiTextEdit. Appending
one word after a table changed three newlines to two and both unspecified
column alignments to explicit left alignment. Undo restored the exact source.
This is permitted by the [current preservation contract](../../../user/markdown-reference.md).

The experiment uses a separate QTextEdit with native history disabled.
Kraken parses and renders the Markdown. The probe maps literal inline runs
in document order, checks intervening text against the fixture grammar and
uses the existing WikiLink occurrence spans for aliases. Qt offsets count
UTF-16 units. Source ranges count Python characters. After one completed
input event the harness verifies the reported change against visible text,
splices the source and regenerates the projection.

| Question | Observed result | Boundary |
| --- | --- | --- |
| Can unrelated text survive? | Exact whole-source equality after typing in bold list text, an aliased ID link, a quote, a table cell and ordinary prose. A temporary UTF-8 file reopened with identical text and projection. | No database, worker, autosave, export or navigation exercise. |
| Can selections survive? | Backward selections round-tripped across Rich and Source inside each tested run, including an emoji. The second occurrence of Water mapped to its table cell. | A selection across runs was rejected and the view restored. Hidden syntax, arbitrary escapes, normalization and boundary affinity need general mapping. |
| Can native input work? | Real Qt key events, plain MIME insertion, emoji backspace and synthetic preedit/commit worked with the safeguards below. Qt exposed an accessible text interface. | The harness supplies event boundaries. No OS clipboard, physical IME, screen reader, drag/drop, rich paste or native interaction acceptance. |
| Can history span modes? | A Rich cell edit and a Source insertion undid and redid with source selections restored. Editing after undo dropped the redo branch. | Explicit snapshot traversal. No shortcut routing, typing groups, memory limits or reverse-selection history. |
| Can structures coexist? | An explicit source operation inserted a fourth nested item. A second operation made it bold. Qt reported list membership and bold weight. The rest stayed exact. | No automatic Enter, indent, outdent, table restructuring or general Markdown command implementation. |

## Two failures that changed the design

1. Deleting the final emoji exposed a terminal space that disappeared from
   the mapped projection. The first run failed to restore the caret. The
   revised experiment retained the exact source and caret by switching to
   Source. For production, first test retaining that space in Rich as the
   existing editor does. Avoid an unexpected mode change during typing.
2. A single Japanese character committed after preedit produced a Qt change
   covering 34 old and 35 new UTF-16 units. The reported range extended beyond
   the mapped prose. The revised probe keeps preedit transient and verifies
   the complete visible result against the insertion at the original anchor.
   Replacement ranges and cancellation still need native validation.

The probe also falls back to Source for a newly inserted code span. Its
ordered string matching, assertions and narrow gap checks are experimental.
They cannot certify arbitrary Markdown. A production mapper must derive
provenance from parsing and reject ambiguous changes before publishing a
revision. Keep the original revision available until validation succeeds.

## Full rebuild cost

Eleven warm repetitions per size after initial projection. Values are
independent medians in milliseconds. Each copy contains a heading, nested
list, bold, ID alias, quotation, table, blank lines and emoji.

| Source characters | Parse | HTML render and Qt load | Mapping | Total |
| ---: | ---: | ---: | ---: | ---: |
| 272 | 1.51 | 0.41 | 0.86 | 2.82 |
| 2,720 | 8.47 | 1.80 | 5.02 | 15.25 |
| 13,600 | 39.21 | 6.99 | 21.79 | 67.79 |

Mapping includes another parse for WikiLink extraction. Repeated mixed
structures stress the parser. These are synchronous hidden-widget costs,
excluding paint, input delivery, caret restoration and disk access. They
cannot establish perceived typing latency or typical world performance.

## Decision for the next experiment

Start with reversible range replacements and directional selections tied
to a revision. Produce offsets alongside parsing and reuse the result.
Measure ordinary typing with an unchanged surrounding structure while
retaining full parsing as a correctness oracle. Compare the updated text,
formatting, identity targets and selections against a fresh projection.
Include syntax-changing edits with distant effects before deciding where
incremental parsing is worth its complexity.

Keep Tab navigation and the existing user-facing modes intact. Before any
rollout, validate context, mode clarity and reversibility under authoring
contracts 5, 6 and 9, then apply the
[Wiki Editor release gate](../../../developer/wiki-editor-beta-release-gate.md).
No production UI, focus behavior, colors or controls changed. Native visual,
theme, narrow-width, human and reader reviews remain outstanding.

## Reproduction

Run from the repository root in PowerShell. The explicit probe stays outside
default test discovery. JUnit properties contain the control text and timings.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/manual/krt198_projection.py tests/unit/test_markdown_content.py tests/unit/test_wiki_tables.py tests/unit/test_wiki_ast.py tests/unit/test_wiki_markdown_grammar.py -o junit_family=legacy --junitxml=artifacts/krt198-phase0.xml
```

Recorded result was 20 probe cases and 92 existing cases passed. Ruff passed
on the probe. No release or human acceptance is implied.

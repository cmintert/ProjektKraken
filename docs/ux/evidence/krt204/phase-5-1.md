# Phase 5.1 — Description layout

[KRT-204](https://linear.app/projektkraken/issue/KRT-204/phase-51-refine-description-table-borders-list-spacing-and-quotations)
follows [Phase 5](../krt203/phase-5.md). The Northern Kingdom example
reproduced the reported offset grid on the production writing surface.
Qt drew the source-first table and the older table controller drew a second
grid over it. Only legacy editors still need the overlay.

## What changed

The [table renderer](../../../../src/gui/widgets/prose_table_view.py)
uses a single collapsed solid grid with the existing
`action_secondary_normal_border` role. Cells have eight pixels of padding,
vertical centering and no extra paragraph margin. Column alignment still
comes from the Markdown delimiter row.

The [prose formatter](../../../../src/gui/widgets/prose_format.py) reduces
list item margins and uses a fixed-pitch font for native disc markers.
The writing face still controls the words. A three-pixel `text_dim` rule
marks each quotation level in the indent. The rules follow wrapping and
scrolling and do not insert characters.

Contracts 2, 3, 5, 6, 7, 8 and 9 apply to the existing KA-04 and KA-20
workflows. **Insert → Table**, cell navigation, Focus, read-only state,
Source access and undo keep their existing routes. No new controls or
changes to the stored Markdown are involved.

## Rendered checks

Run the [capture test](../../../../tests/manual/krt204_writing.py) from
the repository root on Windows to regenerate local PNGs.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q tests/manual/krt204_writing.py tests/unit/test_description_prose.py
```

The 702-pixel dark capture at `db204284` contained six long horizontal
border lines and four vertical lines. After the change, all four renders
show four horizontal and three vertical lines with continuous intersections.
The test checks those pixels, horizontal overflow, exact Markdown and undo.
The scroll test checks nested quote rules with a read-only selection.

| Theme | Wide capture | Narrow capture |
| --- | --- | --- |
| Dark | `dark_mode-702.png` | `dark_mode-352.png` |
| Light | `light_mode-702.png` | `light_mode-352.png` |

Images stay local in `artifacts/krt204`. The captures use iA Writer
Duospace and PySide6 6.10.1 offscreen. The narrow quotation wraps beside
the rule and the population values stay right-aligned. These are automated
render checks. Human review on a native Windows display and other DPI
settings remains open.

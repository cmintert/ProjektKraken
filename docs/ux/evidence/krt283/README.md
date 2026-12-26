# KRT-283 multipart region package and upgrade evidence

Recorded on 2026-12-26 for commit `7512e191`. This is automated evidence. It is
not founder acceptance and not an independent review; both are pending below.

## Packaged application

The package was built with `scripts/build_windows_package.ps1` from a clean clone,
using a fresh environment installed from `packaging/windows/requirements.lock`
(PySide6 6.12.0, Shapely 2.1.2, GEOS 3.13.1). The `pycparser` hook was corrected as
in the release workflow. The build, its package checks and its two-launch smoke test
passed.

In both launches the packaged probe reported a region of three parts: a mainland
with a lake, an island in that lake and a separate islet. The probe saves, reopens,
undoes, redoes and restores a backup. After each step it reopens the database and
compares the feature ID, the part order and every coordinate, for Base Geometry and
for a dated shape. The code is `src/cli/region_multipart_probe.py`.

## Old worlds

Three real worlds were compared. `old_world.py` only reads a world: it upgrades and
draws a disposable copy, and refuses a world that may be in use. Build 0.22.0-beta1
drew one set of copies and the current code upgraded and drew another.

| World copy | Schema | Regions | Pictures | Different pixels | Changed content tables |
| --- | --- | --- | --- | --- | --- |
| A | 8 → 12 | 10 | 3 | 0 | None |
| B | 4 → 12 | 1, with a dated shape | 2 | 0 | None |
| C | 8 → 12 | 0 | 2 | 0 | None |

- Moving one region vertex in a further copy of A changed 119 pixels, so the
  comparison does notice a changed outline. The comparison refuses empty folders,
  unmatched pictures and pictures of different sizes.
- All files of the three source worlds were byte-identical afterwards.
- Every upgrade made a recovery bundle whose database matched the original.
- Build 0.22.0-beta1 refused the upgraded copy of A and left the file unchanged.
- The packaged application opened and upgraded another copy of A, also with a
  matching bundle. Only its own session record differed afterwards.

The pictures cover the map image, markers, paths and regions of each map, drawn
offscreen. They do not cover the rest of the window. These are the results of the
script as corrected after the first independent review, which found that it could
upgrade a world passed by mistake and could pass without comparing anything. They
match the first results. To repeat the comparison, see
the instructions in `old_world.py`.

## Timings

Median milliseconds on a Ryzen 9 9900X, source application, offscreen software
rendering. Three runs on this machine agreed closely. The raw samples of the last
run, including the slowest, are in `timings.json`; `timings.py` repeats them.

| Parts | Vertices | Validate | Merge check | Merge pairs | Save | Paint | Open edit | Drag step |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 100 | 0.1 | 0.1 | – | 1.5 | 1.0 | 18 | 0.7 |
| 3 | 300 | 0.2 | 0.4 | 0.6 | 2.0 | 1.7 | 37 | 2.2 |
| 10 | 1,000 | 0.8 | 1.5 | 2.0 | 3.2 | 4.1 | 78 | 6.8 |
| 50 | 5,000 | 5.7 | 11 | 13 | 13 | 18 | 324 | 41 |
| 100 | 10,000 | 17 | 31 | 31 | 29 | 42 | 671 | 97 |
| 250 | 10,000 | 65 | 132 | 99 | 77 | 67 | 821 | 246 |
| 10 | 10,000 | 5.1 | 8.6 | 13 | 18 | 20 | 645 | 63 |
| 1 | 10,000 | 5.2 | 8.5 | – | 21 | 10 | 618 | 67 |

A drag step is the work for one mouse movement and leaves out the repaint.
"Merge pairs" times a region in which half the parts overlap the other half.

- The largest region in the three old worlds has 195 vertices. Regions of that size
  stay far below any noticeable delay.
- Vertex count alone slows dragging: one part with 10,000 vertices is as slow as ten
  parts with the same total. Part count adds cost from about 100 parts, because
  every pair of parts is compared.
- Dragging would feel slow from about 5,000 vertices. Validation and saving stay
  below 100 ms at every size measured.

These results do not call for a limit. If creators reach such sizes, comparing only
parts whose bounds overlap is the first thing to try.

## Founder acceptance (pending)

**Before you start:** Kraken opens the last-used world at launch, and this version
upgrades it permanently. Older builds then refuse that world. Switch to a practice
world in your usual build first, so that it is the one that opens.

| Step | Expected | Result |
| --- | --- | --- |
| Draw a region, start its border edit and open **Parts and holes** | The section starts collapsed | |
| Cut a lake out, then add an island in it and an islet outside | Three parts and one hole are listed | |
| Drag vertices of a part and of the hole | The outline follows; the shape stays readable | |
| Drag one part over another | The merge is named and previewed before **Confirm** | |
| Press **Enter** on a focused button, then on the map | Only the map or **Confirm** saves | |
| Press **Escape** while drawing a part, then again | First the part, then the edit is discarded | |
| Confirm, undo and redo | One step each way | |
| Close Kraken, reopen the world | The same parts in the same order | |
| Cut a region right through | The preview states the number of parts; it stays one region | |
| Repeat at a narrow window width and in a light and a dark theme | All controls stay readable and reachable | |

- Tester and date:
- Decision:

## Independent review (pending)

The first review on 2026-12-26 repeated two of the timings and asked for the
corrections to `old_world.py` described above. A second review is pending.

Review the KRT-283 commits, this page and the two scripts. Record the reviewer, date
and decision on the Linear issue.

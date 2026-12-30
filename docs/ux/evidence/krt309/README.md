# KRT-309 spatial workload measurements

Recorded on 30 December 2026 on one Windows computer, from source, with the Qt
offscreen platform. The founder agreed the pass marks: an assistant save finishes
within the 10 second request deadline, and no interface freeze is longer than
200 ms. The marks were agreed after a first round of measurements.

```text
python -m scripts.benchmark_spatial_scale --report docs/ux/evidence/krt309/offscreen.json
```

Each size was measured once, varying one size at a time, in a new disposable
world. Raw values are in [offscreen.json](offscreen.json).

These figures replace those of 29 December. That round left the layer panel and
layer model out of the view timings and reported 52 ms for a playhead change with
1,000 features; with the panel open it then took about 1.2 seconds. KRT-310
reports the difference.

## Results

Save, undo and reopen run on the worker thread in the app. View load, playhead
change and label placement run on the interface thread. Times are in
milliseconds.

| Shape | Request size | Assistant save | Undo | Reopen | Playhead change |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1,000 vertices | 38 KiB | 144 | 70 | 31 | 7 |
| 5,000 vertices | 185 KiB, over the cap | 729 | 341 | 118 | 16 |
| 10,000 vertices | 369 KiB, over the cap | 1,444 | 694 | 282 | 28 |
| 100 parts | 13 KiB | 297 | 43 | 25 | 18 |
| 500 parts | 86 KiB | 4,375 | 235 | 76 | 45 |
| 100 holes | 11 KiB | 366 | 32 | 19 | 17 |
| 500 holes | 74 KiB | 7,465 | 169 | 81 | 39 |

| Map content | Assistant save | Undo | View load | Playhead change | Label placement |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 features | 9 | 6 | 409 | 32 | 3 |
| 500 features | 31 | 25 | 9,358 | 102 | 121 |
| 1,000 features | 61 | 48 | 38,050 | 178 | 284 |
| 2,000 features | 120 | 126 | 194,233 | 444 | 1,365 |
| 1,000 dated states | 9 | 5 | 438 | 47 | 10 |
| 10,000 dated states | 48 | 28 | 450 | 48 | 9 |
| 50,000 dated states | 217 | 145 | 444 | 49 | 9 |

Label placement runs shortly after a playhead change. The dated states are spread
over 100 features. Reading them takes 171 ms at 10,000 and 964 ms at 50,000, on
the worker thread. Decoding them takes 75 ms and **246 ms**, on the interface
thread (`FeatureGeometryCoordinator.on_states_ready`).

## Against the marks

| Workload | Meets the marks up to | Exceeded at |
| --- | --- | --- |
| Vertices in one shape | 10,000 | Not reached. Assistants are stopped by the 128 KiB cap at about 3,400 |
| Parts in one region | 500 | Not reached |
| Holes in one region | 100 | 500: saved in 7.5 s here and 11.9 s on 29 December, against a 10 s deadline |
| Opening a map | Below 100 features | 100: view load takes 409 ms |
| Playhead change on one map | 1,000 features | 2,000: 444 ms |
| Label placement on one map | 500 features | 1,000: 284 ms |
| Dated states on one map | 10,000 | 50,000: decoding freezes the interface for 246 ms |

**View load does not meet the freeze mark on a map of any real size.**
`MapGraphicsView.add_marker` recalculates the visibility of the whole layer tree
for every feature it adds, so the time grows with the square of the count. The
code is already on `main`. It was not changed here.

The saves above were run without the deadline and without the transport's size
cap, to see where the time goes. A real assistant request past either limit is
refused.

## Large shapes

The founder decided to document the limit: about 3,400 vertices in one assistant
request. Larger outlines are drawn or edited in the app. Staged geometry is not
built.

## KRT-166 crash

Not reproduced. [stress_krt166.py](stress_krt166.py) drives the real map widget
with 480 markers: it scrubs the playhead 4,000 times while filtering by date,
selecting layers and reloading the layer tree and its markers. On 30 December it
completed all 4,000 steps on both the offscreen and the Windows platform, with the
date filter on in 3,672 of them.

```text
python -X faulthandler docs/ux/evidence/krt309/stress_krt166.py
```

The crash was reported with PySide6 6.10.1. These runs used 6.12.0, the version
the package locks, so they do not show what caused the original crash. The window
was not shown on screen.

## Not measured

- The packaged application and a visible window.
- Process memory and rendering memory. Only Python allocations during the save
  were traced: 31 MiB at 10,000 vertices.
- Date resolution through Events, and dated states linked to Events.
- Picture and map image transfer. KRT-312 step 6 covers it.
- Repeated samples, so small differences between rows mean nothing.

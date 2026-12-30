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
| 1,000 vertices | 38 KiB | 132 | 64 | 29 | 6 |
| 5,000 vertices | 185 KiB, over the cap | 684 | 320 | 125 | 16 |
| 10,000 vertices | 369 KiB, over the cap | 1,366 | 670 | 259 | 28 |
| 100 parts | 13 KiB | 275 | 41 | 22 | 16 |
| 500 parts | 86 KiB | 4,218 | 218 | 74 | 39 |
| 100 holes | 11 KiB | 355 | 31 | 20 | 16 |
| 500 holes | 74 KiB | 7,220 | 158 | 80 | 38 |

| Map content | Assistant save | Undo | View load | Playhead change | Label placement |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 features | 8 | 7 | 23 | 31 | 3 |
| 500 features | 30 | 24 | 109 | 106 | 120 |
| 1,000 features | 58 | 46 | 194 | 172 | 285 |
| 2,000 features | 125 | 127 | 394 | 326 | 1,034 |
| 1,000 dated states | 8 | 5 | 23 | 38 | 9 |
| 10,000 dated states | 45 | 26 | 23 | 39 | 9 |
| 50,000 dated states | 189 | 137 | 23 | 41 | 9 |

Label placement runs shortly after a playhead change. The dated states are spread
over 100 features. Reading them takes 155 ms at 10,000 and 876 ms at 50,000, on
the worker thread. Decoding them takes 76 ms and **218 ms**, on the interface
thread (`FeatureGeometryCoordinator.on_states_ready`).

## Against the marks

| Workload | Meets the marks up to | Exceeded at |
| --- | --- | --- |
| Vertices in one shape | 10,000 | Not reached. Assistants are stopped by the 128 KiB cap at about 3,400 |
| Parts in one region | 500 | Not reached |
| Holes in one region | 100 | 500: saved in 7.2 s here and 11.9 s on 29 December, against a 10 s deadline |
| Opening a map | 1,000 features | 2,000: 394 ms |
| Playhead change on one map | 1,000 features | 2,000: 326 ms |
| Label placement on one map | 500 features | 1,000: 285 ms |
| Dated states on one map | 10,000 | 50,000: decoding freezes the interface for 218 ms |

Opening a map was first measured here at 9 seconds with 500 features and 38
seconds with 1,000, because `MapGraphicsView.add_marker` recalculated the whole
layer tree for every feature. Markers are now loaded in one batch.

A map whose layer rows are not saved yet is slower until Kraken saves them: adding
its features took 0.55 s at 500 and 1.9 s at 1,000, because each row is added to
the layer tree one at a time.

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

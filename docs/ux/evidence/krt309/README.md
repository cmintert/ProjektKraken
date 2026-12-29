# KRT-309 spatial workload measurements

Recorded on 29 December 2026 on one Windows computer, from source, with the Qt
offscreen platform. **The pass marks are proposed, not yet agreed by the
founder**: an assistant save finishes within the 10 second request deadline, and
no interface freeze is longer than 200 ms.

```text
python -m scripts.benchmark_spatial_scale --report docs/ux/evidence/krt309/offscreen.json
```

Each size was measured once, varying one size at a time, in a new disposable
world. Raw values are in [offscreen.json](offscreen.json).

## Results

Save, undo and reopen run on the worker thread in the app. View load and playhead
change run on the interface thread. Times are in milliseconds.

| Shape | Request size | Assistant save | Undo | Reopen | Playhead change |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1,000 vertices | 38 KiB | 238 | 117 | 32 | 4 |
| 5,000 vertices | 185 KiB, over the cap | 1,102 | 582 | 221 | 17 |
| 10,000 vertices | 369 KiB, over the cap | 2,464 | 1,139 | 425 | 47 |
| 100 parts | 13 KiB | 473 | 48 | 25 | 14 |
| 500 parts | 86 KiB | 7,470 | 353 | 130 | 55 |
| 100 holes | 11 KiB | 612 | 58 | 29 | 22 |
| 500 holes | 74 KiB | **11,936** | 218 | 63 | 41 |

| Map content | Assistant save | Undo | View load and first paint | Playhead change |
| --- | ---: | ---: | ---: | ---: |
| 500 features | 30 | 28 | 87 | 44 |
| 1,000 features | 120 | 79 | 112 | 52 |
| 2,000 features | 242 | 163 | **226** | 191 |
| 1,000 dated states | 12 | 6 | 29 | 20 |
| 10,000 dated states | 71 | 30 | 28 | 21 |
| 50,000 dated states | 404 | 232 | 29 | 24 |

Reading the dated states of a map takes 273 ms at 10,000 and 1,379 ms at 50,000,
on the worker thread. Decoding them takes 54 ms and **296 ms**, on the interface
thread (`FeatureGeometryCoordinator.on_states_ready`).

## Against the proposed marks

| Workload | Meets the marks up to | Exceeded at |
| --- | --- | --- |
| Vertices in one shape | 10,000 | Not reached. Assistants are stopped by the 128 KiB cap at about 3,400 |
| Parts in one region | 500 | Not reached |
| Holes in one region | 100 | 500: the save takes longer than the assistant deadline |
| Features on one map | 1,000 | 2,000: load and paint take 226 ms |
| Dated states on one map | 10,000 | 50,000: decoding freezes the interface for 296 ms |

The saves above were run without the deadline and without the transport's size
cap, to see where the time goes. A real assistant request past either limit is
refused.

## Large shapes

Options for the founder:

1. **Document the limit** (recommended): about 3,400 vertices in one assistant
   request. Larger outlines are drawn or edited in the app.
2. Build staged geometry, so an assistant can send a shape in pieces.

## KRT-166 crash

Not reproduced, in partial runs only. [stress_krt166.py](stress_krt166.py)
scrubs the playhead over 480 features while filtering, selecting and replacing
the layer tree. On the offscreen platform it passed step 500 of 4,000 without a
crash and was stopped by a 280 second limit. A run on the Windows platform is
not yet recorded.

## Not measured

- The packaged application and a visible window.
- Process memory and rendering memory. Only Python allocations during the save
  were traced: 31 MiB at 10,000 vertices.
- Date resolution through Events, and dated states linked to Events.
- Picture and map image transfer. KRT-312 step 6 covers it.
- Repeated samples, so small differences between rows mean nothing.

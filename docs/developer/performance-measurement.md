---
project: ProjektKraken
document: Large-World Performance Measurement
last_updated: 2026-09-15
---

# Large-World Performance Measurement

The performance suite is an opt-in diagnostic tool. It generates disposable data,
automates measured application interactions, and writes reports. It does not modify
source code, select optimizations, update baselines, or open a real world in Kraken.

## Run it

From the repository root on Windows:

```powershell
.venv\Scripts\python.exe -m src.performance.runner --quick --target source
```

Run the complete profile matrix:

```powershell
.venv\Scripts\python.exe -m src.performance.runner --full --target source
```

Run one non-standard profile without the full matrix:

```powershell
.venv\Scripts\python.exe -m src.performance.runner --profile relation-heavy --target source
```

Measure an existing packaged build separately:

```powershell
.venv\Scripts\python.exe -m src.performance.runner --quick --target packaged
```

The default packaged location is `dist/ProjektKraken/ProjektKraken.exe`. Use
`--packaged-executable PATH` for another build. Add `--visible` to display the
automated window, `--keep-fixture` to retain generated data, or
`--compare tmp/performance/<run>/metrics.json` to compare without changing that
report.

Quick mode uses the 10,000-event / 25,000-entity standard profile. Full mode also
tests dense dates, relation-heavy data, large content, and temporal-map data. Full
runs take substantially longer. `--profile` accepts any profile in that matrix.

## Outputs and isolation

Every run writes only to `tmp/performance/<run-id>/` and labels its outputs
**MEASUREMENT ONLY**:

- `summary.md`: readable timing and comparison summary.
- `metrics.json`: normalized metrics and raw samples.
- `run-manifest.json`: environment, fixture provenance, status, and integrity proof.
- Per-profile probe, stdout, stderr, settings, logs, and optional retained fixture.

The runner redirects QSettings, application logs, and the fallback worlds directory
into the run folder. Generated databases are deleted unless `--keep-fixture` is
given. Before and after the run, it hashes Git-tracked files and databases under the
repository's real `worlds/` directory. Any difference makes the run fail.

Use `Ctrl+C` to stop a run. Completed profiles and partial failure information remain
available in the run directory. No report is promoted to a baseline automatically.

## Explorer click-to-render

Run the Event and Entity scenarios on the Windows Qt platform:

```powershell
.venv\Scripts\python.exe -m src.performance.runner --full --target source --visible --editor-clicks
```

The editor matrix uses the standard, relation-heavy, and large-content fixtures.
It collects 50 warm switches per route and starts 10 fresh processes per editor
kind. Use `--profile editor-small` for a quick fixture, `--editor-click-samples`
to change the warm sample count, and `--editor-click-launches` to change the
fresh-launch count. Pass `--compare` with a matching run's `metrics.json` to
compare warm p95 and first-open medians. The report shows raw samples, medians,
p95, and maxima. Click p99 requires at least 100 samples.

The timer starts when Qt delivers a plain left press on an Explorer row. First
correct paint is the first paint dispatched to the newly loaded editor content.
Ready to edit also includes the Entity playhead projection when it affects the
open editing tab. Visible settled waits for the open tabs to paint their applied
content, including World context and Media work when visible. The benchmark
measures opening Sheet inside Details and opening World context in its split
pane separately. Entity World Context defers its read while hidden. Compare
`first_tab.entity.world_context` (first paint, possibly a loading message) with
`first_context.entity.finished` (time from opening to the matching context
completion signal, including connection browsing). An unavailable result can
also complete the request. Check the probe logs for errors before interpreting
this as successful data delivery. The synthetic probe allows up to five minutes
per wait within the process watchdog. This is a diagnostic timeout, not a
latency target. The Qt paint timestamps describe
application rendering. Monitor presentation is outside the timer.

For a session in an ordinary world, enable the local trace before starting Kraken:

```powershell
$env:KRAKEN_TRACE_EDITOR_CLICKS = "1"
.\start-kraken.cmd
```

The application appends to `editor-clicks.jsonl` in its log directory. Each row
contains an opaque session and click number, outcome, elapsed phase marks, visible
tabs, and aggregate snapshot sizes. For example, subtract `worker_queued` from
`worker_started` to find time spent waiting for the database worker. Superseded
clicks, cancelled gestures, failed reads, and timeouts appear with their measured
phases. World paths, object IDs, names, and prose are excluded from this file.
Remove the environment variable before the next launch to turn off tracing.

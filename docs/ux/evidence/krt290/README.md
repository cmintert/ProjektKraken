# KRT-290 Event-bound geometry package, upgrade and acceptance evidence

Recorded on 2026-12-27 for the changes on top of `c9cbf89f`. Founder acceptance and
independent review are **not yet recorded**.

## Packaged application

**Passed.** Built with `scripts/build_windows_package.ps1` from a clone of `c9cbf89f`
with these uncommitted changes (`source_dirty: true`), in a fresh environment from
`packaging/windows/requirements.lock` (PySide6 6.12.0, Python 3.13.14), with the
`pycparser` hook corrected as in the release workflow. The build, its package checks
and both smoke launches passed; both launches reported followed borders on two maps,
moved in one step, with undo, redo, unlinking on deletion and backup restore.

The archive is `artifacts/krt290/ProjektKraken-0.22.0-beta1-windows-x64.zip`
(SHA-256 `c477b0d931af2492e212b29b824e3c8bc0e7a154a2c510d0344f1ec5066c9366`). It is a
local test build, not a release.

The packaged probe is `src/cli/region_binding_probe.py`. A region on each of two maps
follows the end of one Event by 2 days, 3 hours and 5 seconds. The probe moves the
Event through the reviewed timing plan, deletes it, undoes and redoes both from stored
history, and restores a backup. After every step it reopens the database and compares
the Event and every state: date, outline and link.

## Upgrade from schema 12

No real schema 12 world was available: the local worlds are at schema 8 or already at
13, and no schema 12 recovery bundle was found. The input is therefore the fictional
world from `fictional_world.py`, **written by the real schema 12 source**
(`db2416bf`), with six fixed states on two regions and one path.

| Check | Result |
| --- | --- |
| Schema | 12 → 13 |
| Dated states | 6 before, 6 after; date, outline and anchor identical; no links |
| Other content, including Event dates | Unchanged |
| Pictures: schema 12 source against current source | 7 pictures, 0 different pixels |
| Recovery bundle | Database matches the original |
| Schema 12 source opening the upgraded copy | Refused (“schema version 13 is not supported”); file unchanged |
| Input world folder | Never opened for writing |

`old_world.py` fails on a world that is not genuinely at schema 12 (version stamp,
migration ledger and columns), on a world without dated states, and on any missing,
added, changed or linked state. `tests/unit/test_bound_upgrade_evidence.py` checks
each of these. The refusal was checked with the schema 12 source, not a packaged
schema 12 build.

To repeat, with `git archive db2416bf` extracted into a new folder `old`:

```text
old>     python <here>/fictional_world.py <run>/world
old>     python docs/ux/evidence/krt283/old_world.py draw <run>/world <run>/old
current> python docs/ux/evidence/krt290/old_world.py upgrade <run>/world <run>/new --keep <run>/kept
current> python docs/ux/evidence/krt283/old_world.py compare <run>/old <run>/new
old>     python <here>/old_world.py refuse "<run>/kept/Northwatch Treaty.kraken"
```

## Founder acceptance

**Use the packaged app and the fictional world only.** Opening any other world with
this version upgrades it permanently, and older builds then refuse it.

1. Unzip `artifacts/krt290/ProjektKraken-0.22.0-beta1-windows-x64.zip` into a new
   folder.
2. Copy the folder `artifacts/krt290/Northwatch Treaty` into its `ProjektKraken/worlds`
   folder (create `worlds` if it is missing).
3. Start `ProjektKraken.exe`. Choose **File → Manage Databases…**, select
   **Northwatch Treaty**, then **Select & Restart**.

All dates are in year 1. The Treaty of Northwatch starts on 10 March and lasts 5 days.
To manage a border, select it on its map and open **Feature actions → Manage historical
borders…**.

| Step | Do | Expected | Result |
| --- | --- | --- | --- |
| A04 | On **The March**, move the playhead from 15 January to 2 February, then back | Ashford March is wider from 1 February; the earlier shape returns before it | |
| A05 | In **Manage historical borders…** for Ashford March, select the 20 March state. **Change timing… → With an Event**: Treaty, **End of the Event**, **After**, 2 days, 3 hours, 0 minutes, 5 seconds, then **Save** | **Applies from** shows 17 March, 03:00:05 before you save. The row then says what it follows | |
| A05 | Do the same for **Coastal Holdings** on **The Coast** | Same date and description | |
| A05 | Close Kraken, start it again and reopen both lists | Both links are still there | |
| A06 | Change the Treaty's start to 20 March and save | **Review date changes** lists both borders, with both maps, moving to 27 March 03:00:05 | |
| A06 | Confirm, then **Undo**, then **Redo** | One step each way; both maps follow; undo gives 17 March again | |
| A06 | **Undo** once more, so the Treaty starts on 10 March | Both borders are at 17 March 03:00:05 | |
| A07 collision | Change the Treaty's start to 25 March and save | Coastal Holdings moves to 1 April 03:00:05. Ashford March stays at 17 March, because it already has a state at that second. The change can still be saved. **Undo** afterwards | |
| A07 uncertain | In the Treaty's **Date details & uncertainty…**, set **Date qualification** to **Approximate** and save | Both borders keep 17 March; the notice says the links pause. Each row says why | |
| A07 uncertain | Set it back to **Asserted** and change the start to 20 March | Both links follow again, to 27 March 03:00:05 | |
| A08 | In **Manage historical borders…** for Ashford March, select the 27 March state, **Edit Geometry**, move a vertex and confirm | The shape changes; the Treaty's dates and the link do not | |
| A09 | Delete that state, then **Undo**, then **Redo**, then **Undo** | **Undo** brings the state back with its date, shape and link; **Redo** removes it | |
| Deletion | Delete the Treaty Event | A notice lists both borders by map and says they keep their dates. **Cancel** keeps everything; after deleting, **Undo** restores the links | |
| Form | At a narrow window width and in a light and a dark theme, open **Change timing…** | All controls stay readable and reachable; **Enter** on **Cancel** never saves | |

The numbers in the rows A05 to A07 were rehearsed through the application's commands on
an upgraded copy of this world. The screens themselves were not operated in that
rehearsal.

## Regression suite

**Failed.** `python -m scripts.release_regression local`: 9,941 tests in 646 modules;
9,914 passed, 5 failed, 6 skipped and 16 did not finish. 642 modules passed. The
candidate was these changes on `c9cbf89f`, committed only in a throwaway clone. The
environment was Python 3.13.14 from python.org's NuGet package, because the runner
refuses the Microsoft Store Python, with PySide6 6.12.0.

| Module | Failure | Rerun on untouched `c9cbf89f` |
| --- | --- | --- |
| `test_ui_manager_layout.py` | 1 test: the test window has no `app_coordinator` | Fails the same way |
| `test_focus_writing.py` | 2 writing-menu tests fail and 1 setup errors | Fails the same way |
| `test_graph_theme_lifecycle.py` | 1 test: “Theme fixture did not settle” | Fails the same way |
| `test_ai_search_manager.py` | Python aborted in `_on_search_thread_finished`; 16 tests did not finish | All 16 pass, also with these changes |

The first three are failures of the base branch. The fourth is intermittent. None of
these modules touches the code added here, but the release gate stays closed until
they are fixed. No coverage report was produced for a failed run.

## Independent review

Not yet done.

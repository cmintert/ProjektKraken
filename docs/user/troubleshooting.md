(help-manual-troubleshooting)=

# Troubleshooting

Find the symptom below, check the active world and preserve any unfinished
work before recovery. The [installation guide](getting-started.md#install-and-launch)
and [backup procedure](import-export-and-backups.md#back-up-and-restore) are the
canonical starting points for package and saved-data recovery.

## The app does not start

1. Confirm that you extracted the complete ZIP before launching it.
2. Confirm that `ProjektKraken.exe` and `_internal` are in the same extracted
   `ProjektKraken` folder.
3. Move the extracted folder to a normal user location such as Documents or
   Desktop, then double-click `ProjektKraken.exe` again.
4. Verify the ZIP against its supplied `.sha256` file. Download it again if the
   hashes differ.

Normal diagnostics are written to `logs/kraken.<process ID>.log` beside the
executable. Each running instance has its own log and rotation set; old process
logs can be removed after those instances exit. If the portable `logs` directory
is unwritable, look in `%APPDATA%\ProjektKraken\logs` on Windows (or the platform
user data directory). Log files rotate at 5 MB with five backups per process.
If rotation fails, writes to that file pause for 30 seconds before another
attempt; a `*.logging-error.txt` file beside it records the latest failure.
Logging failures do not stop edits or saves. Include the relevant log and
failure notice, the package version, and your Windows version when reporting a
problem. AI audit logging is opt-in, uses separate per-process files, and remains
isolated from normal diagnostics.

Normal launches record INFO and higher. For a problem that needs more detail,
start `ProjektKraken.exe --diagnostics` (or
`start-kraken.cmd --diagnostics` from source), reproduce it once, then restart
normally. Diagnostics mode includes DEBUG records for that session; it does not
enable full-content AI audit logging. When reporting an editing failure, include
the matching `operation_id` from the log if present.

Uncaught Python failures, Qt warnings and critical messages, and native crash
tracebacks are written to `logs/faults.<process ID>.log` in the same portable or
user data log directory. Include this file when reporting a crash. It is held
open for the application session so a native failure can write to it even when
the packaged app has no console.

## A saved layout prevents startup

If the application opens, choose **Workspaces → Reset workspace layout**. This restores the
default panel arrangement without deleting world folders.

If it does not open, this menu is unavailable. Report the startup failure with
the diagnostics below before changing settings or world files. Reinstalling
only the executable does not restore a world or its assets.

## AI models are not listed

1. Confirm LM Studio is running and has the required model loaded.
2. Open **Settings → Kraken → AI** and check that the server
   field contains the server address, not an individual API endpoint.
3. Choose **Refresh Models** for the relevant provider and read the connection
   result. Generation and embedding may require different models.
4. Choose **Apply** to save the connection settings. Follow
   {ref}`AI setup <help-settings-ai>` if either model remains unavailable.

Retry the original search or generation only after the connection succeeds.

## Raster editing has paused

Raster editing pauses when a save fails or the selected raster target becomes
stale. Read the visible error, reselect an existing Base or dated state, and
resume only after the underlying save problem is resolved.

## A panel seems to be missing

Choose the panel under **View → Panels**. Kraken reopens its current zone and
activates the panel wherever you moved it. Use **Workspaces → Reset workspace layout** when
necessary.

## Changes are not where expected

Confirm the active world in the title bar, the selected inspector item, the
active map, and the timeline playhead. Dated map content may change as the
playhead moves.

Check **Source** before correcting an Entity value. If a map feature is absent
at this time, locate it in Layers and use **Jump to valid time**. These checks
help distinguish a different historical view from a failed save. See
[time and historical state](temporal-model.md) before changing dates to repair
an apparent discrepancy.

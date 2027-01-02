# Getting Started

In about 15 minutes you build a tiny world with one town, one harbour master and
one very bad night. You start with an empty world and need no sample files. If
Kraken isn't installed yet, begin with [Install and launch](#install-and-launch).

![The Kraken window with the project list on the left, the entry editor in the middle and the timeline below](images/quickstart/ws.png)

**Project** lists everything in your world. The editor shows the entry you are
working on. The **Timeline** sets the date you are looking at.

## 1. Create your world

1. Open **File → Manage Databases…** and choose **Create New**.
2. Name it `Saltmere`. The description can stay empty.
3. Select Saltmere and choose **Select & Restart**.

Kraken closes and opens again in your new world. The window title now ends in
"Saltmere".

![The buttons at the bottom of the window, including Create New and Select & Restart](images/quickstart/manager.png)

## 2. Add a place and a person

People, places, factions and objects are all *entities*.

1. Choose **New… → Create Entity**. Name it `Greywick`, set the type to
   **Location** and choose **Create**.
2. Click into the description. If you can't see it, scroll down or enlarge the
   window. Write: "A busy harbour town of timber houses. Four thousand people live
   here."
3. Choose **Save Changes**.
4. Create a second entity, `Ada Venn`, with the type **Character**. Write: "Harbour
   master of Greywick. She keeps the lighthouse lit and the smugglers nervous."
5. Choose **Save Changes**.

Both names now appear under **Project**.

## 3. Link them

First, link them in the text:

1. In Ada's description, double-click the word "Greywick" to select
   it. Then choose **Link to entry** above the text.
2. Click Greywick in the list, choose **Link**, then **Save Changes**.

![Choosing Greywick as the entry to link to](images/quickstart/link.png)

Then record how they are related:

1. On Ada's **Connections** tab, choose **Connect…**.
2. Type `Greywick`, pick it and choose **Connect**.
3. Choose **Edit**, replace the meaning with `harbour master of` and choose **Apply**.

The **Graph** tab draws your relationships.

![The graph with a line from Ada Venn to Greywick](images/quickstart/graph.png)

## 4. Put the town on a map

Any PNG or JPG works, even a photo of a sketch.

1. Choose **New… → Create Map**, pick your image and give it a name.
2. Open the **Map** tab and choose **Fit to View**. New maps start out tiny.
3. Choose **Add Marker**, click a spot, then choose **Confirm** below the map.
4. A list of your entries opens. Double-click Greywick.

![A marker placed on a map of a coast](images/quickstart/place.png)

## 5. Add an event

An *event* is something that happens on a date.

1. Choose **New… → Create Event** and name it `Ada takes office`.
2. Click it in the Project list to open it.
3. Set the date to `3 May 8`. That's the 3rd of May in year 8.
4. Add a line about what happened, then choose **Save Changes**.

![The event editor with the date 3 May 8](images/quickstart/event.png)

## 6. Let an event change the town

Imagine half of Greywick burns down. You don't overwrite the old town. You tell
Kraken what is true from then on.

1. Above the timeline, choose **Go to date → Enter a date…**. Replace the date with
   `14 March 12` and choose **OK**.
2. Click Greywick and open its **Overview** tab.
3. Choose **Start a new description at this time**. Keep **Create a new event…**,
   choose **OK** and name it `The Great Fire`.
4. Replace the text with: "Half the harbour is ash. Nine hundred people are left,
   living in tents." Choose **Save Changes**.

**Source** below the text should now start with "The Great Fire". Kraken created the
event for you, and the old description stays as it was.

**Made a mistake?** Before you save, choose **Discard** to get the saved text back.
After you save, choose **Undo** from the **Edit** menu at the top of the window. It
takes back one save at a time. Undoing the first save also removes The Great Fire. Then
go to the right date and try again.

![Naming the fire while starting the new description](images/quickstart/dlg.png)

## 7. Travel through time

Keep Greywick open. Use **Go to date** again and enter `1 January 10`, then
`14 March 12`. The town changes with the date.

Year 10:

![Greywick in year 10, described as a busy harbour town](images/quickstart/d10.png)

Year 12:

![Greywick in year 12, described after the fire](images/quickstart/d12.png)

## Now build your own

Write entries, link them, date your events and let them change things. Next, try
[borders that move](maps.md#dated-path-and-region-geometry) or
[your own calendar](timeline-and-calendars.md). This is a beta, so
[keep backups](import-export-and-backups.md#back-up-and-restore).

## Install and launch

### Windows

1. Open [ProjektKraken Releases](https://github.com/cmintert/ProjektKraken/releases)
   and download both files with the
   same version:
   - `ProjektKraken-0.30.1-beta1-windows-x64.zip`
   - `ProjektKraken-0.30.1-beta1-windows-x64.zip.sha256`
2. Put these two files in a folder of their own. Open PowerShell in that
   folder and run:

   ```powershell
   Get-FileHash *.zip `
     -Algorithm SHA256
   ```

3. Compare the reported hash with the value in the `.sha256` file. The letters
   may use different capitalization, but every character must match.
4. Extract the complete ZIP into an ordinary user folder such as Documents or
   Desktop. Do not launch the application from inside the ZIP.
5. Open the extracted `ProjektKraken` folder and double-click
   `ProjektKraken.exe`.

No Python installation, command prompt, or `start-kraken.cmd` is required.
Keep the `_internal` folder beside `ProjektKraken.exe`; it contains the files
the application needs.

Use the exact filenames of the release you download and read its release notes
before updating. Version 0.30.1 uses world database schema 13, as 0.30.0 does,
and upgrades older worlds to it. Back up the complete world folder and retain
the upgrade recovery bundle. To return to 0.22.0 or earlier, use a compatible pre-upgrade copy. For a source checkout,
follow the [developer setup](https://github.com/cmintert/ProjektKraken/blob/main/docs/developer/development.md).

(help-world-manage)=

## Manage worlds

Each world is one folder with its database, manifest and images. Copy the whole
folder to move or back up a world. [Portability and recovery](portability-and-recovery.md)
explains what a database-only backup leaves out.

1. Open **File → Manage Databases…**.
2. Choose **Create New** and enter the new world's details, or choose
   **Add World Folder** and select an existing complete world folder.
3. Select the world in the list and choose **Select & Restart**. Kraken closes
   and opens again in that world. If you have unfinished work, it asks first;
   **Cancel** keeps the current world open.
4. The active world name appears in the application title.

Registration leaves the folder where it is. If the configured database is
missing, obtain the complete world instead of treating a new empty world as
recovery. **Cancel** closes World Manager without switching worlds.

World folders are stored under `worlds/` in portable installations:

```text
worlds/
└── My World/
    ├── world.json
    ├── My World.kraken
    └── assets/
```

## Tips and gotchas

- Copy the entire world folder when transferring a world.
- **Link External DB** is an advanced option for an existing `.kraken` file outside
  the world folder. It reduces portability, separates backup locations, and is not
  suitable for simultaneous multi-user editing. ProjektKraken asks you to confirm
  the resolved path and lets you revoke that approval later.
- A missing linked external database is never replaced with an empty database.
- Do not edit the `.kraken` file while the world is open.
- Use **File → Backup & Restore** before imports or large restructuring work.
- Use **Workspaces → Reset workspace layout** if saved panels make it difficult
  to use. This resets interface preferences, not the contents of your world.

## Interface control reference

These explanations describe the software operation. Inspecting a control does not run it or read your entered values.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-db-list)=

**Worlds** — Choose the world to manage. Each row shows the world folder and,
for a linked external database, its database path. Use the paths to distinguish
worlds with the same name. **Select & Restart** switches to the chosen world.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-create)=

**Create New** — Create a new world in the default worlds folder.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-add-folder)=

**Add World Folder** — Register an existing complete world folder without moving it.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-open-folder)=

**Open Folder** — Open the selected world's folder, or the default worlds folder.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-link-external)=

**Link External DB** — Use a selected external .kraken database for the selected world.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-revoke-external)=

**Revoke External DB** — Remove approval for the selected world's external database.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-delete)=

**Delete** — Delete the selected managed world after confirmation. This is world
management, not an ordinary undoable entry deletion; keep a recovery copy first. The
open world cannot be deleted.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-select)=

**Select &amp;&amp; Restart** — Close Kraken and open it again in the selected world.
Unfinished work is checked first, and cancelling keeps the current world open.

(help-inspect-src-gui-dialogs-database-manager-dialog-databasemanagerdialog-init-self-btn-close)=

**Cancel** — Close World Manager without changing worlds.

(help-inspect-src-app-ui-manager-uimanager-create-file-menu-db-action)=

**Manage worlds** — Create, register, delete or choose a world. Switching worlds is
deliberate and separate from ordinary content undo.

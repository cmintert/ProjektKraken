---
**Project:** ProjektKraken  
**Document:** Project Changelog  
**Last Updated:** 2027-01-02
**Commit:** 963d54ba
---

# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Changed

- *(2027-01-02)* **Developer documentation**: The website now has eight short developer
  pages. Full technical notes moved to `docs/internal`, and interface evidence stays in
  `docs/ux`; both are still in the repository but no longer published. Issue numbers
  are gone from every published page.

- *(2027-01-02)* **Documentation limits**: A new check allows only approved developer
  pages, limits each to 1,000 words and rejects issue numbers in published pages. The
  release steps now include a reviewed update of these pages and the user manual.

- *(2027-01-02)* **Getting started**: The first manual page now builds a small world
  from nothing, with pictures. It no longer needs the Northwatch sample, which is
  not part of the download. It also explains how to recover from a mistake.
  Pictures in offline Help fit the Help window.

- *(2027-01-02)* **Manual names and paths**: 77 control explanations use the text on
  screen instead of variable names. Corrected outdated Settings and layout menu
  paths, and stated that cloud text generation is not available.

- *(2027-01-01)* **Release**: Bumped project and application metadata to
  version 0.30.1.

- *(2027-01-01)* **Development version**: Source checkouts after the published
  0.30.1 beta now report 0.30.2.dev0, and the release skill sets such a version
  after each release.

### Maintenance

- *(2027-01-02)* **Manual check**: Pushes and CI reject control names and menu paths
  that the application does not show. The writing rules ask for steps first, names
  from the screen and introductory pages without a sample world.

- *(2027-01-01)* **Documentation website**: The manual now publishes to GitHub
  Pages from the tagged commit once its beta release succeeds. A manual dispatch
  can publish the newest release; unreleased and older tags are refused. Corrected the developer setup guide, which said
  that a beta tag alone publishes.

- *(2027-01-01)* **Push checks**: A push now also runs the tests that import a
  changed module, so outdated test stand-ins fail before the GitHub regression.

## [0.30.1]

### Tests

- *(2027-01-01)* **Assistant edit test**: The stand-in main window now has an
  entity editor, so the release regression covers the refreshed Event list.

- *(2027-01-01)* **Unsaved changes test**: The stand-in editor now names its
  open item, which a save from the prompt reports.

### Changed

- *(2026-12-30)* **Release**: Bumped project and application metadata to
  version 0.30.0.

### Fixed

- *(2027-01-01)* **Dated descriptions**: Text written for an Event without a
  clock time stays on that Event and no longer overwrites the entity's original
  description. If another uncertain change might apply, Kraken asks where the
  text belongs.

- *(2027-01-01)* **Event choices**: New, renamed, re-dated and deleted Events
  update the "Date this change" list and attribute history at once, without a
  restart.

- *(2027-01-01)* **World switching**: **Select & Restart** now closes Kraken and
  opens it again in the chosen world. Cancelling a prompt keeps the current
  world, and the open world cannot be deleted.

- *(2027-01-01)* **Link to entry**: A link chosen while autosave runs is now
  added. If the text changed in the meantime, Kraken says why no link was added.

- *(2027-01-01)* **Restart logging**: The session log now records whether the
  restart after a world switch worked, including the command if it failed.

- *(2027-01-01)* **World switch drafts**: Saving a draft from the prompt now
  always continues the switch, however fast the save is. **Cancel** keeps the
  current world even while an autosave is running.

### Maintenance

- *(2026-12-31)* **README opening**. The GitHub page now opens with what Kraken
  does, a clip of a border following an army, and a note on download size, the
  unsigned app and AI assistance. A 0.30 screenshot replaces the 0.20 one, and
  the metadata block that GitHub showed as a heading is gone.

- *(2026-12-31)* **Release skill**. The version bump skill now lists every file
  to update, builds with `python -m PyInstaller`, runs the full regression and a
  trial package build before tagging, and covers publishing.

## [0.30.0]

### Maintenance

- *(2026-12-31)* **Dependency security fixes**. The Windows package now uses
  filelock 4.3.0 and transformers 5.25.0, with huggingface-hub 2.5.0,
  tokenizers 0.23.3 and the newly required kernels and tomlkit packages. The
  audit ignores one Pillow ImageMath advisory that has no fixed release.

- *(2026-12-30)* **Main window size limit**. Moved the steps that restore the
  normal window before shutdown out of the main window, so the release
  regression's size guard passes again.

### Changed - 2026-12-30: Edit Base Geometry from the context menu

- **Edit Base Geometry** is a top-level action when you right-click a region or
  path, and in **Feature actions**, at any viewing date. Before, it was only
  reachable through **Manage historical borders/paths…**.

### Added - 2026-12-30: Capture Mode

- **View → Capture Mode** sizes the window to an exact resolution for screenshots
  and recordings, with named social media sizes, saved layouts per size and
  **Ctrl+Shift+F11** to return.
  Windows only. [KRT-313](https://linear.app/projektkraken/issue/KRT-313)

### Changed - 2026-12-30: Milestone V requires no packaged build

- The KRT-311 and KRT-312 runbooks now check and accept the candidate run from
  source. The release gate keeps its Windows package check.

### Fixed

- *(2026-12-30)* **Map placement counts need Maps access**. A generation experiment without Maps read access no longer says how many map placements were left out. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Review follow-up**. Both grounding benchmark scripts run again, and the Maps permission and repeated-row fixes now have tests that fail without them. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Help review for the toolbar fix**. Recorded that the "More actions" explanation still applies, so the release check passes. [KRT-316](https://linear.app/projektkraken/issue/KRT-316)

- *(2026-12-30)* **Kraken no longer keeps a processor core busy while idle**. A button row narrow enough to show "More actions" kept re-arranging itself without end. [KRT-316](https://linear.app/projektkraken/issue/KRT-316)

- *(2026-12-30)* **Entry context no longer names maps without permission**. An assistant without Maps read access still received map names and marker labels with an entry's context and with generation experiments. It now receives neither. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Map names withheld when Maps is switched off mid-request**. Kraken now checks the permission again when it delivers the answer. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Repeated layer rows repaired**. A map that had already saved two rows for one feature now keeps the first, and a row is no longer dropped when its feature and object share an ID. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Strict documentation build**. The workload measurement record is now listed in the documentation index, so the release build no longer fails on it. [KRT-311](https://linear.app/projektkraken/issue/KRT-311)

- *(2026-12-30)* **Maps with many features open quickly**. Kraken recalculated the visibility of every layer after each feature it loaded, so a map with 500 features took about 9 seconds to open and one with 1,000 about 40. It now does this once. [KRT-309](https://linear.app/projektkraken/issue/KRT-309)

- *(2026-12-30)* **Faster timeline scrubbing on maps with many layers**. With the layer panel open, moving the playhead searched the whole layer tree once for each layer, so a map with 1,000 features paused for over a second. Kraken now keeps an index of the tree. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Map names sent without permission to read maps**. Changing the date of an Event that a border follows returned map and feature names to an assistant that may not read maps. It now learns only that maps are affected. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Duplicate layer rows**. A map that had both an old and a new row for one feature kept both under one ID. The old row is now removed. [KRT-310](https://linear.app/projektkraken/issue/KRT-310)

- *(2026-12-30)* **Spatial workload measurements**. Added a benchmark for large map content and documented the sizes tested. [KRT-309](https://linear.app/projektkraken/issue/KRT-309)

- *(2026-12-29)* **Assistant map limits documented**. Assistants use coordinates from 0 to 1, not pixels, and do not change how detail maps are attached. [KRT-308](https://linear.app/projektkraken/issue/KRT-308)

- *(2026-12-29)* **Milestone V guides**. Added session prompts and a live acceptance runbook to the developer manual.

- *(2026-12-29)* **Local path sent to assistants**. Checking a change that affects dates returned the location of the world's database on your computer, including your user name. The reply no longer contains it.

- *(2026-12-29)* **Dragging a marker during an assistant change**. A marker held mid-drag did not count as unsaved work, so an assistant could change that map underneath it. The change now stops, as it does for a brush stroke. [KRT-302](https://linear.app/projektkraken/issue/KRT-302)

- *(2026-12-29)* **Assistant calls missing from the log**. Cancelled calls and requests for operation shapes were not recorded. Both are now. [KRT-306](https://linear.app/projektkraken/issue/KRT-306)

- *(2026-12-29)* **Clearer notice when a border keeps its date**. It could state the same time twice. It now says another state of the feature is already there. [KRT-304](https://linear.app/projektkraken/issue/KRT-304)

- *(2026-12-29)* **Markers losing their layer row**. Undoing a layer change made just after adding a marker could leave the marker without a row. The row now returns. [KRT-307](https://linear.app/projektkraken/issue/KRT-307)

- *(2026-12-29)* **One Undo after deleting a marker**. Deleting a marker, path or region on the map recorded two steps, so the first Undo brought it back in the Default layer. One Undo now restores it where it was. [KRT-307](https://linear.app/projektkraken/issue/KRT-307)

- *(2026-12-29)* **Layer rows added after a map change**. A row could be blank or show an old name, opening a map from an older world could remove a row with its settings, and undoing an assistant change that created the open map showed "Map not found". All three affect only the unreleased layer fix below. [KRT-307](https://linear.app/projektkraken/issue/KRT-307)

- *(2026-12-29)* **Layer panel and saved layers stay in step**. After undoing a new map feature its row stayed in the panel, and redo then left the feature without a row. An assistant adding a layer with a marker in it on the open map lost that layer once the app restarted. Kraken now changes only the rows of new or removed features in the saved layers, instead of saving the whole panel after a refresh. [KRT-307](https://linear.app/projektkraken/issue/KRT-307)

- *(2026-12-29)* **Assistant review outcomes in the log**. Applied proposals were not logged, and one that ran into a conflict was logged as successful. Both are now recorded correctly. [KRT-306](https://linear.app/projektkraken/issue/KRT-306)

- *(2026-12-29)* **Redo after undoing a new map feature**. Undoing a new marker, path or region lost redo, and creating one left an extra undo step that showed nothing. This affected features made by you or by an assistant. Kraken now updates the layers for a new or removed feature without recording a step of its own. Your own layer changes still undo and redo. Steps recorded before this fix stay in a world's history. [KRT-307](https://linear.app/projektkraken/issue/KRT-307)

- *(2026-12-28)* **Moving an Event through an assistant**. An assistant could not move an Event that a border follows, because nothing said which value confirms the change, and asked you to approve it in chat instead. The tools and the error now say to send the fingerprint from validation, and that it is not your approval. Kraken's log now records every assistant call with its duration and what kind of confirmation was sent. [KRT-306](https://linear.app/projektkraken/issue/KRT-306)

### Changed

- *(2026-12-28)* **Map backgrounds from the picker**. A generated picture could only reach Kraken through its picker, which always made a gallery image, so a map could not be created from it. An assistant can now ask the picker for a map background, which Kraken keeps unchanged. [KRT-298](https://linear.app/projektkraken/issue/KRT-298)

- *(2026-12-28)* **Assistants can see how to make changes**. The ChatGPT desktop app cut Kraken's large description of changes down to nothing, so it could not create a map. Kraken now sends a short outline of every change and field that fits, and assistants look up exact shapes with the new `describe_operations` tool. [KRT-299](https://linear.app/projektkraken/issue/KRT-299)

- *(2026-12-28)* **Assistant change requests in the log**. Kraken's log now records each validated or submitted change and each applied proposal with its status and reason codes, without names, text, paths or tokens. [KRT-306](https://linear.app/projektkraken/issue/KRT-306)

### Fixed

- *(2026-12-28)* **Unsaved map work during assistant changes**. Moving an Event now waits for unsaved edits on every map whose borders follow it, and a map edit or brush stroke started while a change is being saved stops that change. Painting counts from the moment the mouse button goes down. One staged picture can no longer be used as both a map background and a gallery image in the same request, which left a broken attachment. Both affect only the unreleased map changes. [KRT-302](https://linear.app/projektkraken/issue/KRT-302), [KRT-304](https://linear.app/projektkraken/issue/KRT-304)

### Removed

- *(2026-12-28)* **Private folder for assistant images**. `prepare_image_import` now always needs a verified image folder. The older destination in Kraken's application data is gone. It was never released. Assistants hand over pictures through the image folder or Kraken's picker. [KRT-298](https://linear.app/projektkraken/issue/KRT-298)

- *(2026-12-28)* **Direct uploads from AI assistants**. Removed the `prepare_upload` tool, its local upload route and its storage before any release. The ChatGPT desktop app's sandbox blocks such connections. Pictures go through the image folder or Kraken's picker. Replaces KRT-293 to KRT-295. [KRT-298](https://linear.app/projektkraken/issue/KRT-298)

### Added

- *(2026-12-29)* **Work management guidance**. Point agents to the approved
  Notion, Linear and GitHub work management protocol.

- *(2026-12-28)* **Map changes by AI assistants**. With the new **Change maps** permission, which is off by default, an assistant can create a map from an image, create and adjust layers, place Entities and Events as markers, paths or regions, choose marker icons, and correct shapes or let them change on a date or with an Event. Each request is one step for undo and redo. The review shows before and after on the map and says what changes and when. Assistants can also read complete large shapes, dated states and the list of marker icons. [KRT-299](https://linear.app/projektkraken/issue/KRT-299) to [KRT-305](https://linear.app/projektkraken/issue/KRT-305)

- *(2026-12-28)* **Map backgrounds through the image folder**. An assistant can hand over a map background through the shared image folder. Kraken requires its checksum and keeps it unchanged. It must be a static PNG, JPEG or WebP image of up to 64 million pixels without a camera rotation tag. The checksum is optional for gallery images. The packaged application checks both. [KRT-298](https://linear.app/projektkraken/issue/KRT-298)

- *(2026-12-28)* **Clearer image transfers**. Assistants are now told on connection to show a generated picture, ask you to save it and then open Kraken's picker, instead of extracting the image data themselves or regenerating the picture. An assistant now waits up to 40 seconds for your choice in the picker instead of stopping at once, and a slow reply cannot extend that limit. The user guide now describes the same steps. A failed image import now says why and what to do. Kraken's log shows each image transfer call and staging failure with its reason, without paths, tokens or identifiers. [KRT-298](https://linear.app/projektkraken/issue/KRT-298)

- *(2026-12-27)* **Event-bound border package check**. The packaged application now proves that borders on two maps follow a moved Event and survive Event deletion, undo, redo, reopening and backup restore. Added a comparison that upgrades a schema 12 world copy and fails on any missing or changed dated state, and a fictional world with an acceptance script. [KRT-290](https://linear.app/projektkraken/issue/KRT-290)

- *(2026-12-27)* **Let a border follow an Event**. In **Manage historical borders…** or **Manage historical paths…**, **Change Date** is now **Change timing…**: a dated state can apply on a date or with an Event's start or end, before or after by days, hours, minutes and seconds. Each row says what it follows or why the link is paused. The review of an Event change lists the borders that move and stay, and deleting a followed Event lists them by map first. Editing a border within the same second as a state now edits that state. [KRT-289](https://linear.app/projektkraken/issue/KRT-289)

- *(2026-12-27)* **Borders follow Event changes**. Changing an Event now moves the borders and paths that follow it, on every map, in the same reviewed and undoable step. A link never restricts the Event: if a date stops being exact, the followed end is removed or two states would share a second, the affected border keeps its date and the review says why. Deleting a followed Event keeps border dates and removes the links. The command line reports the affected borders. [KRT-288](https://linear.app/projektkraken/issue/KRT-288)

- *(2026-12-27)* **Storage for Event-bound borders**. World schema 13 can store a link from a dated path or region outline to an Event's start or end. Opening a world upgrades it after a recovery bundle; older Kraken builds then refuse it. A feature can no longer get two states in the same second. [KRT-287](https://linear.app/projektkraken/issue/KRT-287)

- *(2026-12-26)* **Seconds in dates**. The date control now has a seconds field. Added the rule that resolves an Event's start or end to one exact date, or says why it cannot. [KRT-286](https://linear.app/projektkraken/issue/KRT-286)

- *(2026-12-26)* **Multipart region package check**. The packaged application now proves that a region with a lake, an island and an islet survives saving, reopening, undo, redo and backup restore. Added scripts that time large regions and compare old worlds before and after an upgrade, and recorded their results and the acceptance. The comparison works on its own disposable copy of a world. [KRT-283](https://linear.app/projektkraken/issue/KRT-283)

- *(2026-12-26)* **Multipart region editing**. Add and remove separate parts, fill holes and drag any vertex while editing a region border. Cuts and neighboring regions that split into pieces now stay together as one region. Kraken previews and names parts that will merge before you confirm. Confirm and Cancel stay visible when the edit controls grow. [KRT-282](https://linear.app/projektkraken/issue/KRT-282)

- *(2026-12-26)* **Multipart region reading**. Maps, measurements, spatial context, raster sampling, connected maps and MCP map reads now handle every part of a region, including islands in lakes. The map tooltip shows the number of parts. [KRT-281](https://linear.app/projektkraken/issue/KRT-281)

- *(2026-12-26)* **Multipart region storage**. World schema 12 can hold regions with several parts. Opening a world upgrades it after a recovery bundle; older Kraken builds then refuse it. New or changed region outlines must be valid, while existing invalid outlines still load and do not block other edits. [KRT-280](https://linear.app/projektkraken/issue/KRT-280)

- *(2026-12-26)* **Multipart region model**. Added a domain model for regions with several parts and holes, with validation, measurement and a merge of parts that share area or border. [KRT-279](https://linear.app/projektkraken/issue/KRT-279)

- *(2026-12-25)* **Offline Help verification**. Check required topics and manual links in CI, document review expectations, verify archived resources and exercise extracted Windows Help at two scales. Test draft scrolling and redo across F1. [KRT-90](https://linear.app/projektkraken/issue/KRT-90) and [KRT-91](https://linear.app/projektkraken/issue/KRT-91)

- *(2026-12-23)* **MCP verification**. Document inbox setup and recovery, exercise the transfer in the connector verifier, and test folder isolation and keyboard controls.

- *(2026-12-23)* **Local AI access**. Approve a workspace parent once per connector so Codex can transfer generated images through a verified local inbox. Each session still needs media access. [KRT-268](https://linear.app/projektkraken/issue/KRT-268)

### Fixed

- *(2026-12-28)* **Undo of feature edits after a restart**. Undoing a moved feature or a changed shape on a map did nothing after Kraken was restarted. Kraken now keeps the earlier values with the history. Edits made before this update still cannot be restored this way.

- *(2026-12-28)* **Bug**: Fixed a crash when the Settings Center AI page received a changed persona, generation setting or checkbox, such as when world preferences loaded.

- *(2026-12-27)* **Graph interaction with PySide6 6.12**. The graph page no longer requests Qt's bridge script by URL, which 6.12 refuses, so selecting nodes, drawing connections and updating the graph in place work again.

- *(2026-12-27)* **Crash on repeated semantic searches**. Running searches one after another could close Kraken, because a finished search's worker was destroyed twice.

- *(2026-12-27)* **Checks under the pinned packages**. Updated the menu layout and writing options tests for current behavior, and gave the unplaced history menu a typed callback so the type check passes.

- *(2026-12-27)* **Testing**. Graph authoring now receives the existing database worker thread explicitly, restoring undo/redo and automatic refresh startup tests.

- *(2026-12-27)* **MCP reads with damaged records**. One Event or Entity with unreadable attributes no longer makes context, search or tag reads about other records fail. Records stored with empty attributes now load normally. [KRT-291](https://linear.app/projektkraken/issue/KRT-291)

- *(2026-12-27)* **Event links of borders**. An unrelated Event with unreadable data no longer blocks saving a link. Removing a link can no longer change the border's date in the same step. [KRT-287](https://linear.app/projektkraken/issue/KRT-287)

- *(2026-12-27)* **Event dates on irregular calendars**. A calendar offset that cannot be applied to an Event's date now gives a reason instead of failing. [KRT-286](https://linear.app/projektkraken/issue/KRT-286)

- *(2026-12-26)* **Chronology gaps in Event dates**. A date that chronology rules move by even a few seconds no longer counts as exact. [KRT-286](https://linear.app/projektkraken/issue/KRT-286)

- *(2026-12-26)* **Testing**: Fixed a drag test that never released the mouse button, which made the split-menu hover tests fail when run after it.

- *(2026-12-26)* **Exact Event dates**. Chronology rules can no longer make a vague date count as exact, rounding far from day zero now counts against the half-second limit, and hiding the time fields keeps the time you entered. [KRT-286](https://linear.app/projektkraken/issue/KRT-286)

- *(2026-12-26)* **Date precision**. Editing a date no longer adds a time of day you did not enter, and a date you leave untouched is saved exactly as it was loaded. [KRT-286](https://linear.app/projektkraken/issue/KRT-286)

- *(2026-12-26)* **Map edit keyboard control**. Pressing Enter on a focused button or list during a map edit now uses that control. Before, Enter on Cancel could save the edit. Only the map itself and Confirm save, and holding Enter no longer runs on into the next step. [KRT-282](https://linear.app/projektkraken/issue/KRT-282)

- *(2026-12-26)* **Region outline checks**. Regions can no longer be created without an outline or lose the one they have. Dated outlines are checked exactly as received instead of being silently corrected, including true/false values and malformed hole lists. Editing one dated outline leaves the stored data of the others untouched, and redo restores borders saved by older builds. [KRT-280](https://linear.app/projektkraken/issue/KRT-280)

- *(2026-12-24)* **WikiLinks**. Prevented incomplete generated mentions from
  blocking world reopening. Updated existing worlds' validation rules and added
  tests for failed writes, upgrades, rollback and read-only inspection. [KRT-276](https://linear.app/projektkraken/issue/KRT-276)

- *(2026-12-24)* **Stability**. Hardened MCP inbox reads and cleanup against
  replaced files, guarded splash dismissal during shutdown, clarified benchmark
  and command history typing, and added regression tests for transfer limits
  and cleanup.

- *(2026-12-23)* **Chronology**. Fixed validation so an existing cycle no longer
  hides a new downstream cycle or blocks a valid extension. Added regression
  tests for cycle membership, saved rules and undo, extended the core dependency
  check and lowered the validator's complexity ceiling from 38 to 37.
  [KRT-267](https://linear.app/projektkraken/issue/KRT-267)

- *(2026-12-23)* **Startup**. Restored window size, panels and the last available
  selection before revealing the workspace. Added regression tests for startup
  timing, prompts, failures and cancellation (KRT-275).

- *(2026-12-23)* **Gallery**. Clearing an Entity or Event editor now stops attachment requests and disables image drops until another record is selected. Regression tests cover invalid owners, late replies and reloading.

- *(2026-12-22)* **Architecture**. Keep worker-owned MCP authoring outside the application layer.

- *(2026-12-22)* **Documentation**. Include the MCP authoring guide in the developer manual navigation.

- *(2026-12-22)* **Help**. Connect MCP client and proposal controls to contextual Help and review existing layout changes.

- *(2026-12-22)* **Project Explorer (KRT-260)**. Refresh Entities and Events after multi-record MCP changesets, undo and redo. Added regression tests for direct commits, reviewed changes and restored history.

### Changed

- *(2026-12-28)* **One page for AI assistant permissions**. **Integrations** now has a fixed order: AI access, what assistants can read, what they can change, image folder, connect an assistant and activity. You set permissions once for all assistants and worlds, and changes apply immediately. AI access stays on across restarts and world changes until you turn it off. Assistants can no longer request access, so nothing appears for you to approve, except changes you choose to hold for review. Earlier remembered options and image folders are not carried over. [KRT-297](https://linear.app/projektkraken/issue/KRT-297)

- *(2026-12-26)* **Agent guidance**. Told agents that do not auto-discover
  `.agents/skills/` to check skill descriptions before starting a task and follow
  any that match.

- *(2026-12-23)* **Local AI access (KRT-261)**. Connect an identified assistant in one setup, preview session permissions and optionally remember world preferences. Image imports are included by default when confirming authoring. Same-mode extensions retain existing access, and denied requests preserve staged images. MCP now describes changeset operations and accepts up to 50 operations within 128 KiB.

- *(2026-12-23)* **MCP recovery and verification (KRT-261)**. Recover brief
  authenticated interruptions and check receipts after lost responses. Updated
  Help, added a workload benchmark and tested image imports with a single
  authoring confirmation through the source and packaged connectors.

- *(2026-12-22)* **MCP (KRT-183)**. Clarify server tools and host availability. Test recovery guidance, packaged profile launch and a reviewed 20-operation case with undo.

- *(2026-12-22)* **MCP (KRT-183)**. Show recent sessions, identity errors, permissions and recovery actions in Integrations. Exercise refresh with keyboard, narrow layout and theme changes.

- *(2026-12-22)* **MCP (KRT-183)**. Report recent connector activity and identity in capability diagnostics. Verify isolation, bounded history and revocation.

- *(2026-12-22)* **MCP (KRT-183)**. Upgrade existing Codex and Claude profiles with confirmation. Preserve other settings and test migration and conflict recovery.

- *(2026-12-22)* **MCP (KRT-183)**. Support explicit profile arguments and legacy environment settings. Test anonymous access, conflicts and unavailable keyrings.

- *(2026-12-22)* **MCP documentation and testing**. Document client setup and media sharing, extend packaged connector checks, and cover configuration safety, review drafts, gallery recovery and exports.

- *(2026-12-22)* **MCP (KRT-183)**. Set up Codex and Claude Desktop editing profiles in Integrations. Authoring still requires separate session approval.

- *(2026-12-22)* **MCP (KRT-259)**. Attach generated or locally selected images to Entities and Events with a media grant, native preview, reversible imports and gallery conflict checks.

- *(2026-12-22)* **MCP (KRT-183)**. Preserve unsaved proposal edits during refresh and keep the revised proposal selected after saving.

- *(2026-12-21)* **MCP (KRT-183)**. Guard drafts, scope and disconnects, strip private package records, document permissions and verify crashes and packaged connector recovery.

- *(2026-12-21)* **MCP (KRT-183)**. Add native revision controls, saved field comparisons, attribution and operation matrix tests.

- *(2026-12-21)* **MCP (KRT-183)**. Persist inert proposals and return verified receipts for direct edits with retry coverage.

- *(2026-12-21)* **MCP (KRT-183)**. Migrate world ledgers and verify mixed Undo/Redo and rollback on late revocation.

- *(2026-12-21)* **MCP (KRT-183)**. Add revision reads, typed changeset validation, queued timing planning and conflict tests.

- *(2026-12-21)* **MCP (KRT-183)**. Add profile and process identity, native permission controls and grant isolation tests.

- *(2026-12-21)* **MCP (KRT-183)**. Record the transport, timing, rollback and portability baseline.

- *(2026-12-21)* **Explorer performance (KRT-189)**. Defer hidden Entity World
  Context reads and wait for the current snapshot before polling connections.
  Extend native probe waits, document first paint and context completion
  separately, and test deferred loading and measurement timing.
- *(2026-12-21)* **Development governance**. Document primary workstream,
  scope review, inactive work tracking, and risk-proportionate approval rules.
- *(2026-12-20)* **Markdown formatting (KRT-256)**. Use Format, Headings and table commands
  in Rendered and Markdown source views without switching modes.
- *(2026-12-20)* **Markdown Help and tests**. Updated the writing guide and
  added regression coverage for formatting, spacing, navigation and undo.

### Added

- *(2026-12-20)* **Markdown authoring (KRT-254)**. Entity and Event descriptions support
  checkable tasks, foldable Obsidian callouts and highlighted text. Writing
  settings control callout defaults and the appearance of tasks and highlights.
  Interactive publications respect the initial fold state. Static exports
  include the full text.

### Fixed

- *(2026-12-21)* **Workspace empty states (KRT-258)**. Centered guidance and
  wrapped actions across eight views, kept the Timeline ruler clear, and
  wrapped list controls in narrow panels. Added layout and navigation tests.
- *(2026-12-21)* **Timeline movement (KRT-257)**. Retained proposed Event
  positions during review and restored them on cancellation or failure. Added
  regression coverage for chain movement, duplicate Events and dependency routes.
- *(2026-12-20)* **Markdown editing (KRT-254)**. Callout edits respect the first
  selected line in either direction and preserve unchanged headers. Inserting a
  task keeps list numbering and protects tables and callout headers. Updated
  Help and added regression tests for both views.
- *(2026-12-20)* **Markdown spacing (KRT-255)**. Source uses uniform line spacing. Rendered
  descriptions preserve additional blank lines between blocks and around tables.

- *(2026-12-20)* **Fast Inject (KRT-217)**. Applying a template preserves
  unchanged Boolean and floating-point values, including those in dictionaries
  and lists. Added dialog, reload and undo tests for Entities and Events.
  Simplified row collection and removed the Apply method's complexity allowance.

- *(2026-12-19)* **Embedding settings (KRT-215)**. Unrelated AI and spelling
  settings no longer interrupt indexing. LM Studio embeddings follow the
  saved server address. Added provider refresh and model-switch tests.

- *(2026-12-19)* **Semantic indexing (KRT-215)**. Settings Center accepts a
  new rebuild after cancellation or failure. Added coverage for retries,
  stale job notifications and the full-rebuild warning.

- *(2026-12-18)* **Backup retention (KRT-213)**. Isolate retention by
  world and backup type, verify snapshots, and recover interrupted
  publications without automatically deleting unassigned copies. Updated
  backup settings, CLI, Help, and regression coverage.

- *(2026-12-17)* **Image attachments (KRT-212)**. Recover files and records
  after failed imports, removals and restores. Keep successful images in mixed
  batches and protect replacement files during undo. Return generated IDs
  directly from storage and test SQLite, filesystem and history failures.

- *(2026-12-13)* **World Context Help (KRT-210)**. Document draft timing
  for Event-bound relationships and record the inspection review.

- *(2026-12-13)* **Event World Context (KRT-210)**. Resolve Event-bound
  relationships consistently against unsaved timing in the inspector and
  generation. Historical reads use saved timing. Added regression coverage
  for draft anchors, uncertainty and queued delivery.

### Changed

- *(2026-12-20)* **Engineering handoff (KRT-216)**. Added a project skill
  for implementing one selected Linear issue locally and reporting test
  evidence. Backlog creation leaves implementation under user control.

- *(2026-12-20)* **Engineering reviews (KRT-216)**. Added a project skill
  for read-only reviews of existing code and proposed changes. It checks
  prior decisions and regression risks before recommending a refactor.

- *(2026-12-14)* **Focus writing (KRT-211)**. F11 hides the workspace
  while you write. Reveal tools with F10 or the top edge. Exit focus
  stays visible. Added optional fullscreen and a finer scrollbar with
  the same drag area. Updated Help, visual policy and regression tests
  for navigation, window restoration and scrolling.

- *(2026-12-13)* **Inspector history tests**. Verify that Undo and Redo
  restore the exact description after splitting, resetting and resizing
  the inspector using the editor's Markdown history.

- *(2026-12-13)* **Return to Rendered view (KRT-209)**. Use the button in
  the Source banner or the View menu even when the caret is on a hidden
  Markdown marker. Unsupported formatting stays editable in Source.
  Updated Writing Help and added keyboard, selection and history tests.

- *(2026-12-13)* **Description typing performance (KRT-208)**. Ordinary
  typing and deletion can update the current line in Rich and Source.
  Source link actions reuse the current revision's link information.
  Added regression tests and a repeatable offscreen typing benchmark
  for short, long and oversized descriptions.

- *(2026-12-13)* **Description keyboard editing (KRT-207)**. Ctrl+Backspace
  and Ctrl+Delete remove words. Backspace can promote a populated list item
  or join paragraphs beside formatting. Keyboard and input method edits
  preserve undo context. Cancelling composition leaves the selected text
  intact. Added regression tests for these gestures in the writing surface.

- *(2026-12-13)* **Description editing (KRT-206)**. Reviewed AI Append
  and Replace now share Markdown undo history in Entity and Event drafts.
  Copy and cut preserve complete WikiLinks and formatting. Native edits
  use the selected occurrence even when labels repeat. Added clipboard,
  replacement, undo and autosave regression tests.

- *(2026-12-13)* **Keyboard editing in descriptions (KRT-205)**. Enter on
  an empty quotation or list item now leaves room to type before a table.
  Backspace at the start of a quoted line removes one level. Typing spaces
  before another block keeps the caret in Rich view. Updated Writing Help
  and added keyboard regression tests.
- *(2026-12-13)* **Description layout (KRT-204)**. Removed overlapping
  table grids, centered cell content vertically, tightened list spacing and
  added a theme-aware rule beside quotations. Added light and dark rendering
  checks for wide and narrow writing areas.
- *(2026-12-13)* **Entity and Event descriptions (KRT-203)**. Rich and Source
  now edit the same Markdown document in both inspectors. Lists, quotations,
  inline code, links and tables can be edited without rewriting unrelated
  Markdown. Added autosave, undo and navigation coverage and updated writing Help.
- *(2026-12-13)* **Markdown visual tables (KRT-202)**. The isolated Qt
  adapter now edits GFM table cells, rows, columns and alignment directly
  in Markdown. Undo restores the original spelling and selection. Entity
  and Event inspectors continue to use the existing editor.
- *(2026-12-12)* **Markdown structural editing (KRT-201)**. Extended the
  isolated editor with lists, quotations, ordinary links and inline code.
  Added parser position tracking for link destinations, native Qt formatting,
  structural regression tests and Phase 3 evidence.
- *(2026-12-12)* **Markdown prose editing (KRT-200)**. Added an isolated Qt
  adapter for source-backed paragraphs, headings, emphasis and WikiLinks.
  Added regression tests and recorded the cost of classified plain typing.
  The Entity and Event editors remain unchanged.
- *(2026-12-12)* **Markdown document foundation (KRT-199)**. Added revision
  checks, reversible source edits, directional selections, UTF-16 conversion
  and optional parser offsets. Extended the Qt experiment and recorded timing
  and correctness checks. The production editor still uses its existing history.
- *(2026-12-12)* **Markdown editor research (KRT-198)**. Added an isolated
  Phase 0 Qt probe and recorded source fidelity, selection, input, history,
  structural editing and full-document rebuild costs.
- *(2026-12-12)* **World Context and AI generation (KRT-97, KRT-160, KRT-161)**.
  Event context distinguishes definite and possible overlap from uncertain
  order. Dated retrieval omits unqualified relationship lists. Eligible Entity
  facts receive space before generation limits apply. The bundled Condense
  template now selects Condense when applied. Local generation experiments
  can compare task instructions, explicit timing and types, and fact selection
  separately or together. Desktop generation now uses expanded grounding
  for verified local LM Studio windows of at least 8,192 tokens. Manual
  output limits remain unchanged. Updated Help and MCP fact browsing, added
  regression tests, and recorded synthetic benchmarks and review materials.

- *(2026-12-12)* **Historical attribute editing**. Fields and Sheet now ask
  whether to correct a source Event or record a change when its date differs
  from the viewed time. Autosave waits for outstanding decisions.
  Updated contextual Help and the Northwatch tutorial. Added coverage for
  keyboard navigation, narrow layouts, undo, redo and reopening the world.

### Maintenance

- *(2026-12-18)* **Semantic indexing (KRT-214)**. Made inference results
  explicit and tracked missing records separately from unchanged records
  while preserving desktop and CLI totals. Added regression tests for mixed
  batches and cancellation during provider changes.

- *(2026-12-18)* **Backup tests (KRT-213)**. Removed the obsolete optional
  verification checkbox test from the collection inventory.

- *(2026-12-11)* **AI preview test inventory**. Record the prepared Event and
  fallback preview cases in the reviewed test inventory.

- *(2026-12-10)* **AI settings (KRT-161)**. Unified the portable preference
  cache and world loading path. Added regression coverage for legacy migration,
  world switching, save recovery, draft preservation, and retrieval reuse.
  Updated writing Help for save recovery and the retrieved-context limit.

- *(2026-12-07)* **Region perimeter coverage**. Added regression tests for
  closing edges, unequal map dimensions, and calibrated tooltip measurements.

- *(2026-12-07)* **Graph loading**. Read Entities, Events, and relations once
  per projection. Added regression checks for query counts, legacy endpoints,
  temporal anchors, relation metadata, and CLI export order.

- *(2026-12-06)* **Inspection Help**. Reviewed Add Attribute and Snap to
  Events after the Explorer performance and settings changes. Updated
  the inspection source records for both controls.

- *(2026-12-06)* **Settings (KRT-193)**. Moved local preference application
  into Timeline, Analysis, writing, and AI. Spell-check changes now reach
  open editors, including hidden ones. Expanded the inline spell-check test
  to cover Settings Center and updated its reviewed test inventory entry.

- *(2026-12-06)* **Undo and redo (KRT-192)**. Unified pending history state so
  failed preparation can be retried and delayed acknowledgements cannot
  consume a newer request. Added regression coverage for overlap, history
  clearing, and world switches.

- *(2026-12-06)* **Explorer performance (KRT-189)**. Added opt-in click-to-render
  tracing, Windows benchmark scenarios, reports, documentation, and regression
  tests. Reduced selection latency by opening rows on mouse release, avoiding
  redundant filter rebuilds, and batching attribute table updates.

- *(2026-12-06)* **Command execution (KRT-191)**. Unified the worker's execute,
  undo, and redo paths. Prepared undo state before commit and added tests for
  serialization rollback, retry, and acknowledgement after diagnostic failures.

- *(2026-11-27)* **Tests**: Checked theme delivery after pending frame work
  drains, including when a paint schedules delivery before a window hides.

- *(2026-11-27)* **Tests**: Reconciled the reviewed inventory with three
  obsolete hover tests replaced by Sheet behavior checks.

### Added

- *(2026-12-10)* **Focus writing (KRT-196)**. Added adjustable editor widths,
  paragraph focus, and independent typewriter scrolling for Entity and Event
  descriptions. The caret can stay centered from the first line through the
  last. Long words soft-wrap. Updated contextual Help and added regression
  coverage for the writing controls and editor behavior.

- *(2026-12-09)* **Description font**. Added iA Writer Duospace as an optional
  font for Entity and Event descriptions in Rich and Source modes. Bundled
  all four faces with their SIL Open Font License and added Help, regression
  coverage, and Windows package checks.

- *(2026-11-27)* **FastInject templates**: Added a D&D 5e (2024) monster
  stat block and a Delta Green Agent character sheet.

- *(2026-11-27)* **World Relations preset pack**. Added 63 genre-neutral
  relation definitions as a complete preset and eight category presets,
  with an import guide.

- *(2026-11-27)* **Relation Dictionary maintenance (KRT-185, KRT-76)**:
  Added undoable definition removal with a wording preview and custom key
  migration with a verified backup, impact review, and recovery instructions.
  Added contextual Help and regression coverage for both operations.

- *(2026-11-27)* **Relation presets (KRT-75)**: Added portable import and
  export in the Relation Dictionary, with per-key conflict review and one
  undo action for each import. Added contextual Help and regression coverage.

- *(2026-11-25)* **Relation Dictionary (KRT-73)**: Added a world-local editor
  in Settings → This World. Each undoable edit previews the affected count and
  wording from both ends. Added contextual Help and regression coverage for
  world packages, backups, and narrow layouts across all six themes.

- *(2026-11-24)* **Relation authoring (KRT-72)**: Added searchable type
  suggestions, a preview from either entry, and inline endpoint and lifecycle
  guidance. Preserved free-text types and one-step loose capture. Updated Help
  and added mouse, keyboard, and narrow-layout regression coverage.

- *(2026-11-24)* **Relation wording (KRT-71)**: Added directional wording from
  saved world definitions to Connections, relation previews, GraphView,
  filters, and World Context. Preserved stored types, direction, and timing.
  Updated Help and added regression coverage for both perspectives, caption
  collisions, and world switching.

- *(2026-11-23)* **Authoring (KRT-184)**: Added per-world tag scopes across
  Explorer, Timeline, Relations, and Search, with independent creation tags and
  a way to reveal relevant hidden history.
- *(2026-11-23)* **Relations (KRT-184)**: Added drag and keyboard routes to
  create relationships and connected entries. New entries and their links
  share one undo step, and the graph retains node positions during authoring.

### Fixed

- *(2026-12-11)* **AI prompts (KRT-160, KRT-161)**. Instruction-only trials
  preserve the baseline layout, and evidence exclusions remove only the selected
  sections. Prompt preparation preserves literal context markers in authored
  text, and retrieval keeps the task in scope when a template uses `{description}`.
  Updated contextual Help and added regression coverage for desktop preview and
  queued MCP trials.

- *(2026-12-11)* **Longform (KRT-197)**. Kept matching sections visible in
  filtered desktop and published outlines and paused rearranging until filters
  were cleared. Corrected subtree headings and sibling placement with exact
  undo and redo. Updated contextual Help and added regression coverage.

- *(2026-12-11)* **Typewriter scrolling (KRT-196)**. Kept the caret centered
  when jumping to headings, moving through the draft, or maximizing and
  restoring the window. Updated contextual Help and added regression coverage.

- *(2026-12-10)* **Generation preferences (KRT-161)**. Restored each world's
  generation controls and Entity and Event prompt drafts, including empty
  drafts. Preserved unfinished input during refreshes and kept queued edits
  available for retry or discard when saving failed.

- *(2026-12-10)* **Retrieved context**. Cleared source references and errors
  between searches so a generation preview reported the current retrieval.

- *(2026-12-09)* **WikiLink mentions (KRT-195)**. Reconcile only links recognized
  by the Markdown renderer and use the same Entity alias matching for world
  validation. Normal reconciliation corrects stale mentions for the edited field.
  Updated Markdown Help and added regression coverage for table links, Unicode
  offsets, alias ambiguity, export, and undo. Retired the reconciliation
  command's complexity allowance.

- *(2026-12-07)* **Timeline recurrence (KRT-194)**. Kept each occurrence page
  anchored to its originating marker and discarded stale pages after a refresh.
  Used the same calendar-aware interval for preview and zoom visibility while
  keeping annual occurrences visible at Year and closer. Added regression
  coverage and reviewed contextual Help.

- *(2026-11-27)* **Relation preview (KRT-74)**. Keep the perspective button
  readable in narrow inspectors. The tooltip retains the full entry name.
  Updated contextual Help for the button.

- *(2026-11-27)* **World Context participation**. Event membership links
  appear as direct connections. Event participation uses explicit participation
  keys. Updated the manual and regression coverage.

- *(2026-11-24)* **Help (KRT-71)**: Made the relation direction explanation
  reachable from the wording preview.

- *(2026-11-24)* **Testing (KRT-70)**: Aligned the relation dependency check
  with the shared core temporal validator used by endpoint safety.

- *(2026-11-24)* **Relation safety (KRT-70)**: Protected source-bound timing and
  state-change recipients during endpoint edits, while preserving legacy
  reciprocal rows and history. Added regression coverage for undo, redo,
  transfer, and narrow keyboard authoring.

- *(2026-11-24)* **Scoped authoring (KRT-184)**: Used the focused graph node
  as the Connect source, refreshed Timeline group counts and occurrence marks
  after filtering, and persisted enabled creation tags from older settings.
  Extended regression coverage for all three paths.

- *(2026-11-23)* **Relations (KRT-184)**: Kept the connection handle beside the
  node regardless of label width. Clicking opens a draft and dragging connects
  to a target. Updated Graph Help and WebEngine regression coverage.

- *(2026-11-23)* **Scoped authoring (KRT-184)**: Loaded creation-tag settings
  for the active world and ignored relationship replies from canceled drafts.
  Added in-place lookup retry and protected scope membership edits from
  conflicting editor saves.

### Changed

- *(2026-11-28)* **Relation Dictionary**: Embedded the dictionary in This
  World settings. Definition drafts survive navigation between Settings pages,
  and reviewed definitions save independently of Settings preferences. Updated
  contextual Help, preset import instructions, and regression coverage.

- *(2026-11-27)* **Sheet performance (KRT-187)**: Deferred hidden Sheet rows,
  reduced the cost of building them, and reused attribute controls during
  playhead updates. Updated contextual Help and added regression coverage for
  saving before opening the Sheet, playhead refresh, and template creation.

- *(2026-11-27)* **Sheet tab (KRT-186)**: Aligned inline keys and values in
  Entity and Event sheets, added a single-column view for narrow inspectors,
  and moved arrangement controls into **Edit layout**. Updated contextual
  Help and covered wrapped labels, keyboard editing, and layout state.

- *(2026-11-24)* **Relations and Help (KRT-70)**: Made each creation action save
  one directed relation visible from either endpoint. Retired the CLI
  `--bidirectional` flag with guidance for entering each fact separately.
- *(2026-11-24)* **Architecture (KRT-69)**: Drafted the world relation
  vocabulary schema, consumer audit, and compatibility matrix. Defined how
  world-wide display labels preserve stored keys and lifecycle behavior.

- *(2026-11-24)* **Windows packaging**: Logged the successful package
  world-data check.

- *(2026-11-23)* **World Manager Help**: Documented the displayed world folder
  and linked database paths and recorded the two affected Help reviews.

- *(2026-11-23)* **Relations and Help (KRT-184)**: Renamed the membership
  action to Add to Tag Scope, documented retry, and added regression coverage
  for world settings, stale replies, lookup failures, and editor save guards.

- *(2026-11-23)* **Help and verification (KRT-184)**: Documented scoped
  authoring and graph creation, added contextual Help and regression coverage,
  and retired six legacy graph color exceptions.

- *(2026-11-20)* **World Manager**: Emphasized world names and displayed actual
  folder paths and linked database paths so same-name worlds can be distinguished.

- *(2026-11-20)* **Windows packaging**: Rejected world data and runtime logs
  in staged and release packages. Isolated world selection during smoke tests
  and verified that a clean launch creates and reopens its own Default World.

- *(2026-11-20)* **Windows packaging (KRT-181)**: Corrected the PyInstaller
  build hook for pycparser 3, which no longer uses PLY parser tables.

- *(2026-11-20)* **Release verification (KRT-181)**: Reused exact numeric
  Event timing for Timeline layout and playhead updates. Updated the wiki
  autocomplete regression to check duplicate entry identity across Qt payload formats.

- *(2026-11-20)* **CI**: Installed the semantic-search requirements for the
  manual GitHub type check so mypy can resolve `sentence_transformers`.

- *(2026-11-20)* **UX evidence**: Restored the screenshots referenced by the
  evidence pages, including inline captures and before-and-after links.

- *(2026-11-19)* **Release documentation (KRT-181)**: Listed local UX captures
  by filename so the public manual builds from a clean checkout. Beta tags
  validate the manual and a dispatch from `main` publishes it to GitHub Pages.

- *(2026-11-19)* **Beta verification (KRT-181)**: Updated PySide6 and repaired
  Graph teardown, map picker sizing, and Timeline loading for the release
  candidate. Adapted Qt layout and signal handling to the new bindings, updated
  the Windows dependency lock and Help reviews, and reconciled regression tests
  with current import, editor, map, credential, and Markdown behavior.

- *(2026-11-19)* **Release (KRT-181)**: Bumped project and application metadata
  to version 0.22.0 for beta 1. Updated the README, installation guide, and
  release notes with package verification and schema-8 upgrade guidance.

## [0.22.0]

### Changed

- *(2026-11-19)* **Testing**: Exercised compound offset keyboard behavior
  through the Event editor's Timing options disclosure.

- *(2026-11-19)* **Character Lifespans (KRT-180)**: Added contextual Help for
  opening the birth and death Events from a selected lifespan.

- *(2026-11-19)* **Testing**: Updated the reviewed inventory for the Event
  overflow and lifespan presentation tests, preserving their suite membership.

- *(2026-11-18)* **Event Overview (KRT-179)**: Put the date and description
  first, with advanced timing and writing controls in inline disclosures.
  Let the description expand into spare height. Moved Event type to Details and
  saved-date navigation and Fast Inject to More actions. Updated contextual Help
  and covered narrow layouts, keyboard navigation, and timing drafts in tests.

### Added

- *(2026-11-18)* **Character Lifespans (KRT-180)**: Preserved authored birth
  and death dates, added completed ages, ranges and estimates, and linked
  each date to its source Event. Added reusable temporal calculations and
  regression coverage for calendar precision and keyboard navigation.

- *(2026-11-17)* **Smooth Path (KRT-178)**: Added subdivision that rounds map path
  corners with editable points and keeps both endpoints fixed. Documented the
  preview in Help and tested confirmation, cancellation, and undo.

- *(2026-11-17)* **Projected marker labels (KRT-174)**: Added compact,
  zoom-independent names beneath projected point markers. Covered label
  placement, theme variants and keyboard navigation in the map presentation tests.

- *(2026-11-17)* **Connected map geometry (KRT-175)**: Added read-only projection
  of dated paths and regions, preserving holes and all clipped components.
  Display-only simplification retains topology and source identity. Moved
  projection calculation to a dedicated thread with serialized captures, cached
  source geometry and orderly shutdown. Added topology, responsiveness, rendering
  and larger-data regressions; updated map Help and architecture evidence.

- *(2026-11-17)* **Connected map points (KRT-174)**: Added opt-in, read-only
  point projections across registered maps, with source navigation, authored
  target precedence, conflict reporting, dated trajectories and conservative
  scale/visibility rules. Added feature-owned worker delivery, generation guards,
  map Help and focused regressions. Reconciled only the previously reviewed
  search-test identity replacements in the test inventory for push validation.

- *(2026-11-17)* **Map placement preservation (KRT-173)**: Added exact placement
  preservation when changing parents within a registered hierarchy, with explicit
  manual fallback for unsupported or unstable alignments. Added worker-side stale
  ancestry checks, restart-safe Undo/Redo, geographic invariance and authoring
  regressions, and six-theme narrow/enlarged-text checks. Updated map Help,
  architecture and review evidence; reconciled the existing timeline confirmation
  behavior with its Help explanation and review record.

- *(2026-11-16)* **Flexible map hierarchy authoring (KRT-170)**: Added hierarchy
  management, independent roots, attachment, reparenting and detachment. Parent
  choice now opens a provisional image placement; Apply saves one undoable change
  and Cancel preserves saved relationships. Added opacity, rotation reset, zoom
  and comparison locking, protected draft transitions, viewport restoration and
  parent-authoritative navigation. Aligned rotated preview images with their
  registered outlines on non-square parents. Extracted feature orchestration from MapHandler;
  updated map Help and added interaction, failure and themed-layout regressions.

- *(2026-11-16)* **Map hierarchy foundation (KRT-168)**: Added a detached,
  parent-authoritative hierarchy model and a serialized structural-change
  command. Child deletion guards now include inconsistent legacy roles, and
  registration validation measures the full moved subtree. Added ordered Undo
  and Redo restoration across restarts, atomic command/history persistence and
  asset compensation on failure. A recovery-protected upgrade starts fresh
  history for older worlds while preserving authored data and registrations.
  Added regression coverage and updated architecture, recovery and Help notes.
  The new hierarchy authoring UI remains scheduled for A1.

- *(2026-11-15)* **Maps (KRT-164)**: Added Draw neighboring region to subtract
  an existing border from a retained drawing, preview the result and create an
  independent region. Preserved canceled/failed drafts, exact shared edges and
  one-step object-plus-region undo; guarded source changes and date transitions.
  Added focused regressions, packaged command probing and contextual Help;
  updated architecture and verification notes.

- *(2026-11-15)* **Maps**: Added existing-border tracing and previewed region
  cuts, including holes in Base Geometry and dated states. Extended editing,
  persistence, spatial relations and raster sampling to preserve excluded areas.
  Added the schema compatibility gate, Shapely runtime and packaging dependencies,
  packaged geometry probe and focused workflow regression coverage. Replaced
  touched drawing color exceptions with shared theme-based previews.

- *(2026-11-14)* **Generation review safeguards (KRT-161)**: Added mechanical
  link/table/structure checks, source comparison and explicit warning overrides,
  task operations with source-only editing defaults, creative expansion,
  estimated automatic output allowances and portable preferences. Generation
  excludes weak associations and undated references in dated modes by default;
  MCP trials support context exclusions, output limits and completion findings.
  Added synthetic regressions and evaluation fixtures; updated AI guidance and Help.

- *(2026-11-14)* **Local generation experiments (KRT-160)**: Added session-scoped
  MCP jobs for comparing local LM Studio generations and temporary prompt layouts
  against frozen source blocks, with explicit local consent and no run or
  experiment-count quotas. Desktop and MCP generation share the extracted
  background worker. Added lifecycle, transport and settings regressions and
  updated local-access documentation; reduced streaming complexity from 17 to 13.

### Fixed

- *(2026-11-18)* **Character Lifespans (KRT-180)**: Kept temporal analysis
  running when a birth or death Event used an unsupported date schema. Added
  regression coverage for unresolved dates and preserved links to source Events.

- *(2026-11-18)* **Graph edge labels**: Made relation labels larger and
  horizontal, with theme-aware text and a background that masks the line
  behind each label. Added regression coverage for theme switches and
  incremental graph updates.

- *(2026-11-17)* **Map display preferences (KRT-177)**: Restored Show
  Footprints and Snap across restarts. Kept new footprint previews usable
  when saved footprints are hidden. Added preference and placement
  regressions, updated Maps Help, and reviewed projected point label Help.

- *(2026-11-17)* **Map path labels (KRT-176)**: Aligned labels to readable
  stretches of visible paths and used shared collision handling to keep labels
  clear of the stroke and nearby map labels. Added coverage for reversed paths,
  viewport panning and zoom-independent label size.

- *(2026-11-17)* **Map startup**: Applied the restored timeline playhead to
  both map subscribers before the first map loads. Added a regression that
  distinguishes the viewing playhead from the current world date.

- *(2026-11-17)* **Detail maps and rollback (PR #301)**: Applied authored
  layer settings to projected features, guarded the active canvas, isolated
  malformed trajectories, and corrected very small shared alignments. Reused
  hierarchy data in the parent picker. Fixed file compensation and command
  retry state after rollback, paused timeline playback for time confirmation,
  and updated Help and regression coverage.

- *(2026-11-17)* **Detail maps (PR #301)**: Corrected source layer zoom,
  projected feature keyboard focus, overlays during timeline scrubbing, and
  visibility after Zoom to Footprint. Made the history index portable to
  older SQLite runtimes while preserving legacy undo and redo. Updated
  migration guidance and added regression coverage.

- *(2026-11-17)* **Projected path selection (KRT-175)**: Restricted open-path
  selection to the shared stroke hit area, excluding implicitly filled empty
  interiors. Retained region holes and added a direct Qt regression test.

- *(2026-11-17)* **Background indexing (KRT-172)**: Moved embedding model loading
  and inference off the database worker. Automatic indexing and manual rebuilds
  now yield between bounded database batches, allowing Event/Entity details and
  saves to continue. Reject stale vectors after edits, deletion, settings changes
  and world cleanup; retain session-only queues and existing rebuild feedback.
  Added queue, lifecycle and responsiveness regressions and documented thread ownership.

- *(2026-11-17)* **Timeline**: Added confirmation before Set Current Time
  changes the world's current time, with No selected by default. Added regression
  coverage for declining and accepting while preserving the playhead position.

- *(2026-11-16)* **History compatibility (KRT-171)**: Preserved saved Undo/Redo
  entries containing unlimited layer zoom. A recovery-protected index upgrade
  restores their lookup without resetting history; new layer-property snapshots
  encode unlimited zoom losslessly as null. Corrected layer-tree Undo persistence
  and added upgrade, rollback, reordering and restart regressions.

- *(2026-11-16)* **Map foundation review (KRT-168)**: Accepted legacy null map
  attributes, recovered safe assets even after rollback-hook failures while
  preserving independent file replacements, and indexed active history lookups
  to avoid scanning the archive on every edit. Added focused regressions.

- *(2026-11-15)* **Packaging**: Moved the isolated region-geometry database
  probe to the offline CLI layer, restoring the application dependency contract
  while preserving packaged smoke verification and geometry workflow coverage.

- *(2026-11-15)* **Map layers (KRT-166)**: Rebuilt the destination group index
  after layer removal when moving a layer, preserving proxy mappings and sibling
  indexes when the group's row shifts. Added proxy lifecycle regressions with
  temporal filtering enabled and disabled. This fixes the confirmed move-helper
  defect; the reported rapid Timeline scrubbing crash remains under investigation.

- *(2026-11-15)* **Maps (KRT-165)**: Restored the captured viewing date after
  signal delivery when playback advances during neighboring-region object choice,
  keeping the raster aligned with the timeline even after picker cancellation.
  Made **Cut this region** explicit in Base Geometry and dated border edits:
  the named edited region loses the drawn area or another region's overlap;
  other regions stay unchanged. Added operand captions, updated Help and
  picker fanout plus drawn/existing-cutter save/undo/redo regressions.
  Empty-cut warnings name the covering region, explain why Use cut is unavailable,
  and identify the displayed outline as the region before cutting.
  Kept narrow-layout test fonts independent of optional screenshot capture.

- *(2026-11-15)* Wrapped region trace and cutter actions at narrow map widths.
  Added cutter inspection Help and reviewed the affected map edit explanations.

- *(2026-11-14)* Kept changed-source policy commands on Bash when running
  smoke CI on Windows so the base-ref environment variable expands correctly.

- *(2026-11-14)* Run the lean smoke suite on Windows, the primary desktop
  platform, retaining all assertions. Removed temporary native-debugger wiring.
  Linux startup still exposes a PySide application-event-filter native crash.

- *(2026-11-14)* Capture the startup subprocess's native crash backtrace
  in smoke CI while preserving its actual exit-code assertion.

- *(2026-11-14)* Pinned the lean Qt smoke runner to Ubuntu 24.04 to avoid
  unreviewed operating-system changes from ubuntu-latest.

- *(2026-11-14)* Enabled Python crash stacks in the Linux smoke job to
  diagnose the remaining post-startup native crash.

- *(2026-11-14)* Installed missing XCB shape and fixes libraries for the
  Linux smoke job's virtual display; retained a quiet Qt startup probe.

- *(2026-11-14)* Added an uncaptured Qt display probe to diagnose Linux
  smoke-runner initialization failures before test collection.

- *(2026-11-14)* **Entity editor**: Kept the description source caption and
  value on one row with wrapping for longer values; added narrow and wide
  inspector layout regression coverage.

- *(2026-11-14)* Run Linux smoke tests under a software-rendered virtual
  display, allowing the real startup test to use OpenGL-capable Qt views.

- *(2026-11-14)* Fixed import ordering in two timeline evidence scripts so
  GitHub's Ruff check passes.

- *(2026-11-14)* Updated five reviewed test inventory identities to match
  committed shutdown and temporal-rendering regression changes.

- *(2026-11-14)* Semantic search result selection now loads the corresponding
  Entity or Event through guarded navigation, preserving Explorer filters.
  Matched result typography and selection colors to Project Explorer and added
  entity/event navigation regressions.

- *(2026-11-14)* **Entity search index rebuild**: Fixed the Entities-only
  rebuild option sending an invalid object type; added selection regressions.

- *(2026-11-14)* **Consistent temporal rendering (KRT-163)**: Replaced competing
  date renderers with one canonical presentation for Timeline Events, collapsed
  groups, repeating occurrences, captions and navigation. Asserted/calculated
  dates specifying a day or finer now use filled markers consistently; actual
  uncertainty retains its windows, halos and caps. Preserved source precision,
  mathematical bounds and authored data; removed superseded rendering APIs.
  Added parity and persistence regressions, architecture guards, a six-theme
  render tool, and synchronized manual, Help review and visual-contract updates.

- *(2026-11-14)* **Clean shutdown (KRT-162)**: Preserved native ownership of active
  description documents to prevent paint-device warnings during teardown while
  retaining Rich/Source undo history. Database cleanup now completes through
  queued signals without blocking the GUI or forcibly terminating its worker;
  native widgets are destroyed before logging and diagnostics stop.
  Routed batched legacy Event enrichment through its repository, removing an
  unnecessary database facade method and restoring the architecture gate.
  Added subprocess, worker lifecycle, undo and legacy-reference regressions.

- *(2026-11-12)* **Description view preservation**: Kept ordinary prose with
  trailing spaces editable in Rich view by matching the cursor check to the
  editor's restored spaces. Added caret/source regressions and verified wiki-link
  return preserves the original writing mode, selection and scroll position.

- *(2026-11-12)* **Portable note links (KRT-159)**: Converted description
  wikilinks to allocated Obsidian filenames and retained native identity maps
  for edited-note reimport. Preserved aliases, table cells, literal examples and
  unresolved references, including ambiguity outside an export selection.
  Hardened note filenames, added export/import/undo regressions and documented
  the supported round trip and its limits.

- *(2026-11-12)* **Visual description tables (KRT-158)**: Rendered GFM tables as
  editable cells with row/column operations, column alignment, inline formatting
  and cell keyboard navigation. Preserved exact untouched source, stable links,
  surrounding prose, local and persistent undo, and GFM save/reopen behavior.
  Added focused regressions and updated editor Help and the Markdown reference.
  Owner confirmed table behavior in the running application on 12 November 2026.

- *(2026-11-12)* **Shared Markdown profile (KRT-157)**: Unified description,
  Longform and document-export parsing on CommonMark with tables, strikethrough,
  URL recognition, identity-bearing wikilinks and existing reading extensions.
  Preserved exact unedited source and visible line breaks. Added sanitized HTML
  structure rendering, DOCX strike/alignment, dependency alignment, packaged
  parser/licence checks, cross-destination regressions and a Markdown reference.

- *(2026-11-12)* **Pasted Markdown preservation (KRT-150)**: Keep pasted Markdown
  structures in Source view and preserve unsupported HTML clipboard structures as
  editable markup. Retain table cells, lists, quotes, code, strikethrough and
  Unicode through save/reopen. Preserve native Undo/Redo across Rich/Source view
  changes, retain Markdown reference definitions, and save pasted web links using
  standard Markdown syntax. Added clipboard, selection, history and persistence
  regressions and updated editor Help.

- *(2026-11-10)* **Pasted description formatting (KRT-141)**: Clear Formatting
  removes imported text colors and backgrounds from the selection or current
  paragraph in Rich view. Preserved link targets, paragraphs, caret and selection;
  grouped cleanup into one Undo step. Added paste, theme, range and persistence
  regressions and updated the existing editor Help.

- *(2026-11-10)* **Persistent custom-type colors (KRT-149 follow-up)**: Replaced
  predefined categories and colliding hashes with 24 theme-aware palette entries
  assigned to each world's actual types. Assignments travel with the database,
  survive restart/filtering/sorting and remain unchanged when types are added.
  Retained inactive assignments for undo/re-add and balanced reuse after palette
  exhaustion. Added portable persistence, thread-delivery and collision regressions;
  updated Explorer Help and the visual vocabulary. Owner human verification accepted.

- *(2026-11-10)* **Explorer type differentiation (KRT-149)**: Replaced nearby
  hashed hues with stable theme-owned category colors that meet text contrast
  requirements in all six themes. Long Entity names retain a visible type cue;
  full names and custom types remain available through tooltips and accessibility.
  Preserved selection, checkboxes and authored Graph/Timeline presentation.
  Owner human verification accepted on 2026-11-10.

- *(2026-11-10)* **Compound Event offsets (KRT-145)**: Follow Event supports
  separate direction, years, months and fractional days. Ordered calendar
  calculations preserve uncertainty, dependencies, saved references and undo/redo;
  invalid intermediate dates remain unresolved. Existing single-unit offsets
  retain their meaning. Updated Event Help and calendar regressions. Owner human
  verification accepted on 2026-11-10.

- *(2026-11-10)* **Map summary regression coverage**: Updated the inherited
  presence-summary assertion to include the group date bounds already shown
  by the settings dialog, retaining the joint-presence check.

- *(2026-11-10)* **Consistent completion feedback and Event labels (KRT-156)**: Show
  "Deleted" only after confirmed deletion, in a nonmodal notification that
  disappears after 2.5 seconds. Keep checked items when deletion is canceled
  or fails. Share the same nonmodal 2.5-second presentation for other undoable
  deletions, document removals, relation creation and Obsidian exports. Export
  errors remain visible until acknowledged. Event lists and linked Event cards
  now lead with the name, followed by the date. Notification expiry explicitly
  hides the window, arms its timer after presentation, and cannot be postponed
  by repeated show events. Added notification lifecycle logging for diagnosis.

- *(2026-11-09)* **Filtered Explorer authoring (KRT-148)**: Kept the active
  Entity or Event independent of filtered list refreshes. Creation preserves
  search, tag and category filters, with a full Explorer row pinned for an
  active entry outside the results. Added selection, save and row-action
  regressions and updated Explorer Help. Owner human verification was accepted
  on 2026-11-10 using the recorded automated evidence.

- *(2026-11-09)* **Attribute cell focus (KRT-143)**: Single-click and keyboard
  focus now frame the current editable attribute cell immediately, using the
  theme focus role. Selection and focus changes preserve values and the existing
  double-click/typing edit gestures. Added theme, keyboard and type-specific
  editing regressions and reviewed the existing Help bindings.

- *(2026-11-09)* **Layers-to-map panning (KRT-140)**: Returning the pointer to
  the map after selecting a Layers row now returns navigation focus to the map.
  Space-drag pans instead of toggling the selected row's visibility, while
  text editors and keyboard interaction inside Layers retain their focus.

- *(2026-11-09)* **Map settings consolidation (KRT-140)**: Combined map-level
  actions and scale/calibration in one Map settings menu, grouped by scale,
  hierarchy and detail-map footprints, with deletion separated. Removed the
  duplicate Map actions button while retaining Fit to View, native toolbar
  overflow, existing handlers and confirmation guards. Updated Help and focused
  menu, keyboard and presentation regressions.

- *(2026-11-09)* **Map settings ownership (KRT-140)**: Unified feature properties
  under Feature actions, added visible group and map-surface settings routes,
  and named each editor and opacity control's target. Group scope, inherited
  restrictions and icon sizing versus zoom visibility are explicit. Unchanged
  legacy zoom settings retain their original values and basis. Updated map Help,
  inspection bindings, focused regressions and six-theme presentation evidence.

- *(2026-11-09)* **Visible Entity history actions (KRT-146)**: Linked events in
  Overview’s History & context now owns Event creation, existing-Event linking
  and empty-state guidance. Removed the hidden Timeline container, corrected
  picker placement and read-only wording, and updated Help and composed-editor
  keyboard, theme, narrow-layout and draft-preservation regressions.

- *(2026-11-09)* **Historical association direction**: Changing an associated
  Event preserves the relation direction, identity and authored attributes.
  Added regression coverage for both directions through undo and redo.

- *(2026-11-08)* **Theme scope teardown crash (KRT-144)**: Theme delivery now
  discards scopes destroyed during callbacks and stylesheet updates. Reentrant
  updates preserve the latest theme generation and pending paint work. Added
  regressions for root/chrome teardown and generation replacement.

- *(2026-11-08)* **Actionable MCP failures (KRT-151/KRT-152)**: Preserved specific
  cursor/date errors and safe availability reasons through the bridge. Transient
  failures, deadlines and overload retain retry guidance; capabilities publish
  concurrency limits. Context attachment omission is distinguished from effective
  session grants, with the old boolean sentinel explicitly deprecated.

- *(2026-11-08)* **Automatic MCP semantic preparation (KRT-139)**: Enabling local
  semantic sharing starts preparation automatically after secure startup. Saved
  changes refresh the index after edits settle, and Stop cancels pending refresh.
  The form shows a retry action only when preparation is unavailable; installed
  models remain offline-only. Updated lifecycle tests, Help and rendered evidence.

- *(2026-11-08)* **MCP review follow-up (KRT-139)**: Preserved ordinary authored
  attribute names while counting protected-field omissions. Shared search defaults
  to enabled scopes; semantic lexical fallback reports top-K truncation without
  unusable cursors. Tag facets use set-based queries. Dead semantic helpers revoke
  readiness through queued, generation-safe delivery. Shared frame bounds support
  the full 64 MiB public-text budget after JSON escaping. Added regression tests
  and clarified the read contracts in Help.

### Added

- *(2026-11-09)* **Entity lifecycle authoring (KRT-146)**: Added canonical
  historical Event creation and linking for birth/death, creation/destruction,
  founding/dissolution and optional reversals. Event dates retain unknown and
  qualified timing. Added evidence-based character living status, explicit
  lifecycle analysis with legacy compatibility, relation-aware snapshot refresh
  and atomic undo/redo. Included command/persistence regressions and reproducible
  six-theme UI and Help evidence.

- *(2026-11-08)* **MCP audit and time reads (KRT-153/KRT-154/KRT-155)**: Added exact
  paged calendar definitions, saved world Now and observed playhead/system clocks,
  revision-bound saved relationship counts and a world-wide edge inventory that
  includes Event-to-Event links. Added protocol, concurrency, temporal and audit
  regressions, source verification, sharing disclosure and reference Help.

- *(2026-11-08)* **Richer session-scoped MCP reads (KRT-139)**: Added revision
  preconditions, typed result contracts, exact text/context paging, ranked Unicode
  search and facets. Separate session options expose saved Longform structure,
  map facts, attachment captions and bounded image previews. Optional explicit
  preparation uses installed local embeddings and an ephemeral public-fact index;
  lexical fallback remains available. Relevant context inputs avoid rejecting
  small questions solely because unrelated world data exceeds 5,000 records.
  Added focused regressions, benchmark and packaged connector verification,
  offline helper packaging fixes, setup documentation and indexed evidence.
  Packaged and independent three-client acceptance are tracked separately.

- *(2026-11-06)* **Optional local MCP access (KRT-119)**: Session-only sharing of
  saved world facts through an authenticated localhost endpoint, a bundled console
  connector, and Settings/status-bar Stop controls. Read tools preserve temporal
  evidence and reject writes, stale cursors and revoked sessions. Added client
  packaging helpers and setup/privacy Help; desktop conversation compatibility
  remains subject to independent client verification.
  Runtime install projections, startup coverage and hashed Windows pins include
  MCP. Initial settings reads wait for database readiness during startup.
  Added public attributes/tags and source identity, calendar-aware timing,
  batched object reads, a world overview and bounded filtered browsing with
  possible date overlap. Optional lossless compact responses pool repeated facts
  without changing descriptions, temporal evidence or omission indicators.

- *(2026-11-02)* **Event recurrence (KRT-131)**: Ordinary Events can repeat by
  calendar date, weekday rule or elapsed-day interval, forward, backward or both
  from their authored date. Optional bounds and fixed durations apply to calculated
  occurrences in a zoom-aware, clustered Timeline strip. Circular date pins use
  ordinary Event label styling. Recurrence shares the
  explicit date-save boundary; historical Events and world-state effects remain
  independent. Added recurrence Help and persistence, calendar and UI regressions.

- *(2026-11-01)* **Timeline movement (KRT-128)**: Added **Adjust offset** and
  **Move chain** drag modes for dependent Events, with calculated previews,
  Escape cancellation, reviewed changes, and atomic Undo/Redo. Calendar offsets
  retain their units; ambiguous moves and changes to authored uncertainty are
  rejected rather than converting or detaching timing. Updated Timeline and
  Event Help, preservation/history regressions, and native rendering evidence.

- *(2026-11-01)* **Batch metadata editing (KRT-127)**: Explorer can edit tags
  or one typed custom attribute across checked Entities and Events. Preview
  counts changes and overwritten values; Apply verifies saved metadata and
  creates one undoable batch. Internal metadata, unrelated fields and checked
  selection are preserved, including entries hidden by a type filter.
  Added workspace Help, reviewed control bindings, command/history and GUI
  regression coverage, and rendered evidence with remaining acceptance limits.

- *(2026-11-01)* **Documentation (KRT-126)**: Added a source-extraction guide
  and reusable v4.0 prompt for externally drafted Lore JSON, with preparation,
  identity, timing and source-review safeguards, limited validation evidence,
  and links from the manual and import workflow.

### Fixed

- *(2026-11-07)* **Architecture (KRT-119)**: Moved the MCP database-provider
  type to its worker-side read task, preserving the app-layer dependency
  boundary without changing queued reads or session behavior.

- *(2026-11-03)* **Testing (KRT-137)**: Aligned the calendar-bound span
  regression with the retained single Timeline row while preserving date-bound,
  hit-region and bounding-box assertions.

- *(2026-11-03)* **Documentation**: Linked the KRT-137 and KRT-138 evidence
  pages from the UX contents so strict documentation builds include both.

- *(2026-11-03)* **Testing (KRT-137)**: Updated the reviewed inventory for
  renamed single-span Timeline tests and added hover-only caption coverage,
  replacing assertions for the deliberately removed three-row presentation.

- *(2026-11-03)* **Timeline grouping (KRT-138)**: Settings Center refreshes
  available tags and event counts while preserving selected order, colours,
  keyboard focus and pending edits. Selected tags with no matching events remain
  available rather than silently clearing the grouping.

- *(2026-11-03)* **Timeline readability (KRT-137)**: Events show their name
  and one mark or unlabeled span bar. Removed separate Starts, Ends and Duration
  rows and written date captions; existing hover details and authored timing
  remain unchanged. Compact bounds also govern packing, dragging and wire routing.

- *(2026-11-02)* **Recurring marker selection**: Choosing the sole occurrence
  in an already-open marker menu no longer emits a second Event selection.
  Added explicit single-marker and cluster keyboard regression coverage.

- *(2026-11-02)* **Help theming**: The native Windows Help title bar now follows
  the active theme when opened and when themes change.

- *(2026-11-02)* **Testing**: Identified exported notes by their own frontmatter
  UID in the filename-collision regression, preventing relation target UUIDs
  and directory enumeration order from selecting the wrong expected link.

- *(2026-11-01)* **Timeline drag performance (KRT-130)**: Removed preview
  starvation during continuous movement. Added immediate provisional feedback,
  cached component previews, bounded background scheduling and incremental
  presentation. Dragging retains authored timing and full review before Apply;
  updated Help and native performance evidence distinguish pending positions.

- *(2026-11-01)* **Import/export integrity (KRT-121–126)**: Unified reviewed
  validation and UUID-first identity matching; retained distinct temporal
  Relations and authored date precision. Added Lore v2 calendar context,
  deterministic selected dependencies, typed native tables, preservation-capable
  Markdown notes, and CLI review/confirmation with persistent Undo. Retired the
  unused direct worker import routes and documented preservation boundaries.
  Added round-trip, restart and UI regressions and lowered complexity ceilings.
  Native Lore exports now use exchange v2; direct `ImportService.import_batch`
  writes are retired in favor of reviewed transfers.

- *(2026-10-31)* **Testing (KRT-120)**: Retained registered Qt windows through
  orderly teardown so garbage collection cannot delete a parent during queued
  toolbar measurement. Preserved explicit widget deletion and added lifecycle
  regressions for both registration spellings.

- *(2026-10-31)* **Documentation (KRT-120)**: Added current and historical theme
  performance evidence to the UX navigation so strict documentation builds
  include both reports without suppressing orphan-page warnings.

- *(2026-10-31)* **Test inventory (KRT-120)**: Recorded the intentional graph-theme
  regression rename from forced page reload to in-place recoloring. Retained its
  `ci_fast` membership and the rest of the reviewed inventory unchanged.

- *(2026-10-31)* **Theme switching (KRT-120)**: Updated Settings first after Apply,
  then refreshed visible workspace panels and deferred hidden panels until shown.
  Kept global geometry stable, removed duplicate styling, coalesced button sizing
  and cached SVG icons. Recolored loaded graphs without restarting physics and
  reused Longform rendering while preserving authoring and navigation state.
  Corrected the native-dialog theme import that prevented application startup.

- *(2026-10-31)* **Theme verification (KRT-120)**: Added isolated settings and
  credential-safe benchmarks, six-theme rendering tools, startup/lifecycle and
  authoring regressions, reviewed Help bindings and semantic visual cleanup.
  Recorded roughly 90% less Apply feedback delay and 65%/78% lower settled latency
  in matched fixtures, with native Windows checks and review limits documented.

- *(2026-10-30)* **Timeline loading (KRT-118)**: Indexed timing facts once per
  connected component and removed only provably neutral constraints from the
  internal relaxation graph. Retained authored evidence, exact/open bounds,
  diagnostics, cancellation and the 200 ms load budget. Added semantic and
  linear-scan regressions and recorded before/after performance verification.

- *(2026-10-30)* **Windows release dependencies (KRT-118)**: Regenerated the
  hashed package lock with filelock 4.2.1 and setuptools 84.1.0 to clear the
  pre-tag advisory audit. Kept the other 90 distribution pins unchanged and
  recorded isolated wheel and compatibility verification.

- *(2026-10-30)* **Release regression (KRT-118)**: Isolated CLI backup paths on
  each platform, completed the Timeline settings double, and waited for exact
  workspace alignment after queued reflow. Kept both wall-clock benchmark
  workloads and limits while disabling coverage tracing only for those two test
  bodies; functional coverage retained the same 5,866 application lines. Recorded
  Linux/Windows verification and the failed candidate's release evidence.

### Changed

- *(2026-11-09)* **Cleanup**: Kept UX evidence images locally and removed them
  from Git tracking. Added scoped image ignore rules while retaining evidence
  notes and metadata in the repository; existing Git history is unchanged.

- *(2026-11-01)* **Date-change review (KRT-129)**: Named affected relationships,
  reign boundaries, state changes and map uses; grouped shared dates and explained
  their Event timing sources. Added collapsible Timing details with shared quiet
  controls, candidate import names and stale-label protection. Updated contextual
  Help and added consequence, persistence, import and six-theme layout regressions.

- *(2026-10-30)* **Release (KRT-117)**: Bumped project and application metadata to
  version 0.21.0 for beta 1, updated the release date, and rolled accumulated
  changes into the release section. Refreshed the README, installation examples,
  release notes and publication copy, including schema-4 upgrade guidance and
  the distinction between release preparation and published packages. Recorded
  release-preparation verification and documentation-review boundaries.

## [0.21.0]

### Added

- *(2026-10-29)* **Dependency visibility and trails (KRT-115)**: Choose All,
  Selected, Show dependency trail or Off from the Timeline or Settings. Selected
  shows direct connections; Trail follows the selected Event's whole connected
  Follow Event network, including branches and merges. Modes preserve event
  placement and wire routes. New installations start in Selected; existing
  enabled/disabled preferences become All/Off. Includes synchronized toolbar,
  overflow and Settings controls, updated manual/contextual Help, regression
  coverage, reproducible capture tooling and six-theme evidence.

- *(2026-10-28)* **Timeline dependency strands (KRT-114)**: Show dependencies
  toggles colored, directional connections between Events with Follow Event
  timing sources. Connections meet event sides; branches and merges share a
  strand color. The preference is remembered and available in Settings → Timeline.
  Includes endpoint/routing regression coverage, a reproducible capture tool,
  six-theme evidence, and updated manual, contextual Help and visual vocabulary.

- *(2026-10-27)* **Event timing (KRT-113)**: Event starts and independent ends can
  follow another Event's start or end with day or calendar offsets. Joint timing
  validation preserves uncertain evidence, reviews cascades, and applies each
  accepted change with its projections as one undoable operation. Source and end
  removal is blocked while timing references remain.

### Storage

- World schema 4 supports unresolved Event coordinates without inventing dates.
  The backed-up migration preserves authored records and command history. Older
  application versions reject upgraded worlds; retain the reported recovery
  bundle when upgrading.

### Fixed

- *(2026-10-30)* **Contextual Help**: Recorded the Help impact review for the
  Event end-controls layout; existing explanations and anchors remain accurate.

- *(2026-10-30)* **Event editor**: Kept expanded end date and duration controls
  directly below their disclosure, with timing evidence underneath. Added
  narrow and normal-width coverage for layout and independent disclosure states.

- *(2026-10-29)* **Timeline wire routing (KRT-116)**: Added smooth bypasses around
  intervening Event clusters and separate crowded tracks without modulo reuse.
  Shared-source branches fan out; paths preserve endpoint sides and protect
  labels, selected strokes and arrowheads. Panning reuses prepared routes, and
  cold routing is coalesced outside background painting. Added reproducible
  multi-blocker, real-widget and 5/20/50/100-wire comparisons, routing regressions
  and updated contextual Help.

- *(2026-10-28)* **Event timing drafts (KRT-113)**: Autosave saves fields outside
  the Date frame while date, time, source, endpoint, offset and interval edits
  wait for Save Changes. Cascade review no longer interrupts those multi-step
  edits; saving other fields retains the timing draft.

- *(2026-10-28)* **Event timing (KRT-113)**: Follow Event edits remain saveable
  after accepted Timeline changes without losing writing or finer stored date
  precision. Completed calculations close their progress window before a single
  readable date-change review; Cancel retains the draft.

- *(2026-10-27)* **Stability (KRT-112)**: Deferred inspector reflow until Qt
  finishes layout traversal, fixing the reproduced resize crash. Routed Context
  calendar/attachment callbacks to GUI-thread slots and Graph settings refresh
  through its coordinator. Corrected thread and UI test fixtures; the complete
  `ci_fast` run passed 2,721 tests with 3 skipped. Recorded crash-log analysis
  and disposable real-worker runtime evidence.

- *(2026-10-25)* **Control alignment**: Matched Name, Type and Fast Inject heights
  after style/font changes, aligned Project filter fields with their actions,
  and added 12 px between inspector tabs/actions and page content. Preserved
  narrow writing space, added regression coverage and reviewed Help bindings.
- *(2026-10-25)* **Menu themes**: Removed native split-dropdown chrome behind
  Fit View's themed caret. Shared menu buttons now retain the active action
  surface across themes and states while preserving separate action/menu clicks.

### Changed

- *(2026-10-28)* **Event timing verification (KRT-113)**: Updated migration,
  architecture, manual and contextual Help documentation, retained six-theme
  rendering evidence, and added solver, command, history and authoring coverage.
  Isolated Qt test lifecycles and waited for exact rendered button states.

- *(2026-10-26)* **Connection browsing (KRT-109)**: Entity World Context can load
  saved direct connections in batches, including custom predicates and both
  directions, independently of bounded AI inputs. Counts and stale-page recovery
  distinguish loaded facts from incomplete results. Attributes remain in the
  Entity editor and description-generation input; human Context retains only
  description changes, with timing and sources. Updated Help/manual guidance,
  regression and dependency coverage, action-label fixtures, and reproducible
  performance/rendering evidence with documented follow-up work.

- *(2026-10-25)* **Readable World Context (KRT-110)**: Separate fact rows,
  timing and source lines, counted sections, local Show all disclosures and
  Expand all / Collapse all for loaded entries. State-change records and weak
  associations are labelled separately; omitted records remain explicit. Updated
  contextual Help and documentation, regression tests, action-label fixtures and
  reproducible six-theme rendering evidence.

### Added

- *(2026-10-27)* **Map timing (KRT-111)**: Added Event start/end bindings for
  feature and group presence, shared Map/Relation endpoint and offset controls,
  calendar month/year shifts, lossless fractional offsets and precision limits.
  Preserved uncertainty, legacy metadata, inherited transition identity and
  unresolved references through live refresh, undo and portable transfers.
  Added worker-owned validation, regression/dependency coverage, contextual Help,
  user documentation and reproducible theme/native evidence. This is a
  development checkpoint; feature clarification and human acceptance remain open.

- *(2026-10-25)* **Temporal Entity World Context (KRT-96)**: Added synchronized
  At playhead, History to playhead and All history modes, saved-state provenance,
  qualified uncertainty and named supporting Events. Entity prompt preview prepares
  context in the background and can generate from the exact reviewed messages.
  Existing history APIs and Event Context remain available without a world migration.
  Added regression coverage, contextual Help, isolated rendering and action-label
  fixtures, and recorded owner acceptance with explicit evidence limits. Extracted
  temporal projection/read responsibilities and removed the improved builder's
  complexity allowance.

- *(2026-10-24)* **Activity workspaces (KRT-108)**: Added a collapsible six-activity
  navigation rail, automatic per-workspace layout retention and custom workspace
  management. Switching reuses live panels and preserves authoring context.
  Existing named layouts migrate to custom workspaces; reset affects only the
  active arrangement. Compact navigation starts collapsed with subtle icons;
  View remains the route for individual panels. Added contextual Help, user and
  architecture documentation, state-preservation regressions and capture tooling.

- *(2026-10-24)* **Settings Center (KRT-55)**: Consolidated configuration into
  one searchable, modeless window with Kraken and This World scopes, shared
  Apply/OK/Cancel behavior and conflict handling. The main **Settings** action
  opens the center directly; duplicate configuration launchers are removed.
  World policies for derived WikiLink relations and index exclusions now travel
  with their world. Default and world themes are independent, LanguageTool
  credentials use the OS credential store, and targeted resets preserve worlds,
  credentials and saved resources. Added migration, transactional undo, draft
  and navigation regressions, isolated presentation capture tooling and updated
  the settings reference and contextual Help. Fixed settings snapshots for
  populated worlds such as Northwatch.

- *(2026-10-23)* **Timeline (KRT-107)**: Overlapping events now stay in
  chronological lane order, with earlier events above later ones. Zooming uses
  the fewest rows allowed by that ordering and reclaims spare rows automatically.
  Packing measures text and marker extents instead of reserving 400 pixels for
  every label, allowing separated events to share rows.
  **Compact lanes** beside **Fit View** optionally resets placement preferences
  without changing event dates or the viewed time.
  Added layout, lifecycle and measured-bounds regressions, architecture and manual
  guidance, Help inspection coverage and a reproducible review probe.

- *(2026-10-22)* **Documentation (KRT-105)**: Adopted the complete authoring
  standard, aligned contributor and agent guidance, and added review and
  reader-testing forms. Revised the user manual with a Northwatch tutorial,
  conceptual explanations and corrected task routes while preserving Help
  identities and control-reference locations. Updated Help-bundle tests for
  complete page inclusion and searchable new guides. Human acceptance remains
  pending.

- *(2026-10-22)* **Workspace**: Added subtle, themed Phosphor close buttons
  for all panels and checked View > Panels entries for closing and reopening
  them while retaining their widgets and drafts. Saved layouts remember closed
  panels and their locations.
- *(2026-10-22)* **Workspace**: Enabled drag ordering within each pane and
  insertion at the drop position when moving panels between panes. Added GUI
  coverage for ordering, layout restoration, close controls, theme changes,
  and panel menu state.

### Fixed

- *(2026-10-24)* **Reviewed test inventory (KRT-55, KRT-108, KRT-94)**:
  Reconciled nine retired test IDs with the settings and workspace changes.
  The two spell-dialog action cases now use shared inline-toggle coverage;
  graph-button presence and settings-menu tooltip checks retire with those
  launchers, with direct Settings navigation and Settings Center coverage.
  Four legacy named-layout checks give way to activity-workspace persistence,
  reset, rename and deletion tests; alphabetical legacy-menu ordering is retired.
  The moved-panel action test now follows the View menu route. Recorded newly
  collected tests and their current suite membership in the reviewed inventory.

- *(2026-10-24)* **Keyboard navigation (KRT-94)**: Kept Tab/Shift+Tab within
  the active panel and added F6/Shift+F6 movement between visible regions.
  Prevented completion Tab from editing descriptions; added explicit Source
  indentation/tab commands with local keyboard undo. Preserved Focus writing,
  drafts and restored focus after panel moves. Updated Help, contracts and
  reviewed inspection bindings; added keyboard/workspace regressions, an isolated
  native review probe and bounded owner-acceptance evidence. Aligned stale
  workspace tests and ignored generated browser-review artifacts.

- *(2026-10-23)* **History**: Used shared semantic panel, row, button and
  caption styles; preserved selection, scroll and focus across theme changes.
  Added theme-rendering and context-preservation coverage and removed seven
  replaced legacy visual-policy exceptions.

- *(2026-10-22)* **Help**: Declared workspace panel-close inspection, updated
  panel visibility, tab ordering, saved-layout and compact connection-row guidance,
  and recorded the reviewed presentation changes. Added inspection coverage for
  draft retention and recreated close buttons across all workspace zones.

- *(2026-10-22)* **Timeline**: Kept the playhead marker visible across the
  viewport when zoomed in. Added rendering coverage for zoom levels, narrow
  and wide layouts, and on-screen and off-screen positions.
- *(2026-10-22)* **Workspace**: Aligned content with panel tabs using shared
  12 px horizontal insets across all 11 panels. Checked header and body geometry
  in every workspace zone, dark/light themes and normal/narrow widths, and
  updated Graph overflow coverage to use the complete panel.
- *(2026-10-22)* **Connections**: Collapsed the inline editor pane after
  saving or cancelling so the overview reclaims its space. Kept feedback visible
  outside the pane and added Entity/Event coverage for closing and reopening it.
- *(2026-10-21)* **Release regression (KRT-103)**: Prepared the disposable
  infrastructure test artifact directory on Linux and Windows before pytest
  creates its isolated temporary files.
- *(2026-10-21)* **CLI (KRT-104)**: Repaired index dispatch, attachment
  imports and owner types, map marker bounds, import world targeting,
  machine-readable create output, and false-success failure paths. Added a
  backed-up legacy attachment repair command, corrected the CLI reference and
  examples, and verified the contract with focused tests and a preflight gate.
- *(2026-10-21)* **Windows beta packaging (KRT-100)**: Remove the duplicate
  packaging contract test step from the runtime-only package job. Its test
  module imports pytest, which that environment intentionally excludes; the
  exact-source full regression already runs those tests. Document how to
  rebuild an unchanged beta tag after a workflow-only correction.

### Changed

- *(2026-10-23)* **Testing**: Recorded the intentional replacement of the
  History hover-style test with theme-rendering and context-preservation tests
  in the reviewed collection inventory.

- *(2026-10-23)* **Documentation**: Rewrote the README around user workflows,
  retained the workspace screenshot and portable-install guidance, linked the
  maintained guides, and clarified source generation of the Northwatch sample.

- *(2026-10-22)* **Workspace**: Standardized the gap beneath panel tabs to
  12 px across all panels. Added geometry checks for moved panels in dark and
  light themes at normal and narrow widths.
- *(2026-10-22)* **Connections**: Displayed each relationship on one line
  using the tooltip's source-to-target wording and timing. Long rows use an
  ellipsis with the full assertion in the tooltip; added Entity/Event coverage.
- *(2026-10-21)* **Worker architecture (KRT-101)**: Moved semantic indexing,
  its model cache, queue, Windows safety probe, and suggestion queries into a
  worker-thread service while preserving the existing Qt slots and signals.
  Added worker-boundary coverage, updated architecture documentation, and
  ratcheted the worker-size ceiling downward.
- *(2026-10-21)* **Help review (KRT-104)**: Recorded the reviewed attachment
  batch and marker-position command effects; the existing gallery and map Help
  explanations remain accurate.
- *(2026-10-21)* **Release**: Bumped project and application metadata to
  version 0.20.1 for beta 1 and updated package references, release notes,
  publication copy, and readiness status after the 0.20.0 beta 1 packaging
  attempt failed.

## [0.20.1]

### Fixed

- *(2026-10-21)* **Windows beta packaging (KRT-100)**: Update Pillow and
  certifi to audited releases and force UTF-8 output for the package workflow's
  dependency audit after the beta 1 package job stopped before building.
  Prepare corrected beta release notes for the new candidate.
- *(2026-10-20)* **Release regression (KRT-103)**: Accepted repeated passing
  unittest subtest reports in shard evidence, stabilized Qt gallery teardown and
  layout checks across runners, and added focused verifier coverage.
- *(2026-10-20)* **Release regression (KRT-103)**: Accept independent GitHub
  runner images for initial shards while recording each environment and rejecting
  drift during a shard or across its recovery attempts. Added regression tests
  and documented the failed first remote run.
- *(2026-10-20)* **Release CI (KRT-100)**: Verify complete one-line action labels
  by available width and unclipped glyph bounds across font backends. Let the
  manual full regression report all failures in one run while retaining its
  failing exit status and coverage upload.
- *(2026-10-20)* **Release verification (KRT-100)**: Reserve actual empty menu
  space in the Help fallback regression instead of assuming a style-dependent
  frame pixel is outside every action. Verified with production application QSS.
- *(2026-10-20)* **Map navigation (KRT-102)**: Space-drag pans across interactive
  regions, paths, markers, labels and edit handles without changing authored data.
  Restore the previous tool, cursor and interaction state after release, focus or
  grab loss, and tool changes; suppress abandoned pan releases. Added real Qt
  scrolling, draft/painting protection and post-pan editing regressions.

### Changed

- *(2026-10-20)* **Release regression (KRT-103)**: Replace release-only serial
  pytest with deterministic exhaustive shard planning, supervised module
  processes, durable fault diagnostics, reviewed recovery and fail-closed coverage
  aggregation. Share the runner with local release preflight; require exact-SHA
  regression evidence before tagged package builds and publication. Preserve lean
  push/PR checks and separate Windows acceptance. Add disposable fault tests and
  documented provenance, retention and performance measurement.

- *(2026-10-20)* **Release**: Bumped project and application metadata to
  version 0.20.0 for beta 1, updated the release date and README package
  references, added linked beta release notes, refreshed the README layout
  screenshot with the current Northwatch Demo workspace, and limited preference
  path guidance to the supported Windows release.
- *(2026-10-20)* **Release preparation (KRT-100)**: Reviewed the connection-ownership API
  guard and bounded worker growth with an exact ceiling; documented architecture
  rationale, verification limits and the beta publication sequence. Updated stale
  WAL-isolation, unsaved-change and creation-refresh regressions to the current
  ownership and coordinator boundaries, isolated component theme-test state and
  probe styling, aligned drop/heading-menu regressions with current controls and
  semantic theme inputs, corrected stale preview, layout, label-preservation and
  local-viewer expectations, and prepared matching itch.io publication copy.

## [0.20.0]

### Added

- *(2026-10-18)* **Connections (KRT-93)**: Entity and Event Connections share a searchable, semantically grouped
  overview with UUID-based selection and an inline editor below it.
  Browsing, draft guards, read-only References and the full relation editor remain
  available. Vocabulary-backed wording and human UX acceptance remain pending
  under KRT-93.
- *(2026-10-18)* **Connections (KRT-93)**: Inline relationship Meaning is an editable suggestion dropdown;
  authors can enter new phrases without a separate Custom type field. Existing
  suggestions retain their stored keys when their readable captions are shown.
- *(2026-10-18)* **Testing and documentation (KRT-93)**: Added shared overview
  regressions, theme/width capture tooling, user guidance, Help inspection entries
  and staged UX evidence. Framed the inline editor and refreshed its scrollbar
  styling on theme changes.

### Changed

- *(2026-10-20)* **Startup (KRT-99)**: Initial event/entity load failures now
  dismiss the startup splash and expose the existing error status. Added queued
  failure/splash regressions, corrected stale relation-only refresh assertions
  and reconciled the renamed theme test in the collection baseline.

- *(2026-10-20)* **Worker failures (KRT-38)**: Centralized event, entity and map
  load failure reporting with safe operation/type/stack-location diagnostics.
  Preserved user messages, missing-database guards and queued loading behavior;
  added signal-contract and real-thread displayed-data regressions and a bounded
  worker failure inventory.

- *(2026-10-19)* **Writing (KRT-39)**: Extracted spell-check scheduling, worker
  lifecycle, suggestions and underlines from WikiTextEdit, with a separate
  settings dialog and compatible public editor APIs. Disabling or closing rejects
  late results; theme changes refresh underlines without changing writing or undo.
  Read-only spelling suggestions remain visible and disabled. Added lifecycle,
  authoring-context and dependency regressions, Help reviews and render evidence.

- *(2026-10-19)* **Temporal entity editing (KRT-42)**: Separated detached mutation
  planning from command-owned persistence. Preserved field ownership, masking,
  dated ordering, atomic saves, checkpoints and serialized undo/redo. Added pure
  planning and failure/replay regressions, a dependency guard and complexity
  ratchet, with architecture and verification evidence.

- *(2026-10-19)* **Relation handling (KRT-98)**: Extracted existing captions,
  suggestions, inline previews and reversal assessment into pure core helpers.
  Preserved relation wording, stored keys, drafts and mutation behavior; documented
  semantic consumers and the future vocabulary integration boundary. Added focused
  compatibility regressions, dependency guards, reproducible render tooling and
  baseline comparisons; reviewed affected Help source records.

- *(2026-10-19)* **Timeline (KRT-41)**: Extracted event reconciliation and pure
  lane packing. Background layouts use detached GUI-measured intervals and reject
  obsolete results after event, zoom, calendar or grouping changes. Batched
  removals retain earlier layout invalidations, including an emptied timeline.
  Preserved scene ownership, grouping, selection, navigation and presentation.
  Added focused regressions, dependency/complexity ratchets, architecture notes
  and reproducible rendering evidence.

- *(2026-10-19)* **Documentation (KRT-40)**: Linked temporal save extraction
  evidence from the UX navigation tree for the strict documentation build.

- *(2026-10-19)* **Entity editing (KRT-40)**: Extracted temporal save preparation
  into a pure snapshot service. Ownership dialogs abandon stale choices after
  context changes, and submitted intent remains independent of newer drafts.
  Preserved checkpoint-first acknowledgement, autosave, source corrections and
  Save Changes/Discard presentation. Added focused regressions, an architecture
  guard, rendered evidence and scoped Help reviews; documented the boundary and
  removed the temporal-save complexity exception (16 to 7).

- *(2026-10-18)* **Inspector acceptance (KRT-45/KRT-81)**: Recorded completed
  guided native review and adopted written task outcomes in place of the matched
  video/baseline comparison gate. Preserved historical evidence limits and kept
  workspace Tab navigation in KRT-94.

- *(2026-10-18)* **Menus and review (KRT-78)**: Made disabled menu commands
  visibly distinct using the shared theme role. Recorded guided native acceptance
  of date navigation, save feedback, validation and presentation; tracked workspace
  Tab navigation separately in KRT-94.

- *(2026-10-18)* **Documentation (KRT-77)**: Recorded the guided native review
  pass at normal and approximately 360 px inspector widths. Accepted written
  question-and-answer review in place of required video and uncoached discovery.

- *(2026-10-15)* **Startup performance (KRT-92)**: Skip unrelated Qt events
  before global Help, shortcut and Focus writing handlers inspect widget ancestry.
  This reduces the startup stall during world-theme restoration while preserving
  existing Help routes and authoring behavior. Added regression coverage for
  context lookups during theme-event floods.

- *(2026-10-15)* **Control explanation shortcuts (KRT-89)**: Shift+F1 explains
  the supported control under the pointer without clicking or moving focus.
  Ctrl+Shift+F1 explains the focused control or highlighted menu action.
  Unsupported targets show brief feedback; retain modal and draft safeguards.
  Updated shortcut guidance, contract, regression coverage and guided human
  review evidence, including the relation-entry discoverability finding.

- *(2026-10-15)* **Interface inspection (KRT-89)**: Expanded canonical control
  explanations across workspace menus, Explorer, inspectors, writing, Timeline,
  Map/Layers, Connections, Longform, Graph, Search, Analysis and settings/transfer
  dialogs. Added disabled-target feedback, menu and overflow targeting, associated
  form labels and direct search destinations. Keep existing specialist meanings,
  F1 precedence and authoring safeguards. Added explicit source-review drift
  checks; new prose and manual workflow acceptance remain subject to human review.

- *(2026-10-14)* **Expert Help curation (KRT-89)**: Integrated 20 individually
  approved task texts, separated evidence/chronology and historical/source landing
  sections, and added reciprocal concept links and an inspection-target guide.
  Preserved topic IDs and nine control excerpts. Added feature-documentation
  review guidance, focused relevance checks and selectable-topic theme capture.

- *(2026-10-14)* **Relation tests / Help acceptance (KRT-88)**: Corrected two
  Entity dialog tests to use the explicit detailed/full editor menu routes;
  retained signal and dialog assertions. Recorded Christian's approval of the
  nine Help excerpts at revision `32e391d2` and corrected the failure diagnosis.

- *(2026-10-13)* **Help search and inspection (KRT-88)**: Search the packaged
  manual as you type, with local Ctrl+F, keyboard results and retained queries.
  Native Shift+F1 and Help > Inspect control explain 20 reviewed control meanings
  using nine canonical excerpts. Preserve drafts, selections, map operations and
  Focus writing through popup dismissal and modifier-key chords.
- *(2026-10-13)* **Help verification (KRT-88)**: Added relevance, native
  inspection, control-inventory and authoring-state regressions plus six-theme
  search/explanation capture. Extracted Entity attribute destination choice and
  lowered its save-method complexity ceiling from 23 to 19 without changing
  baseline/dated ownership behavior. New excerpt prose awaits human review.

- *(2026-10-13)* **Relation persistence (KRT-37)**: Extracted authored relation
  validation and mutation preparation into a focused service. Commands now require
  canonical endpoint UUIDs for creation, edits and redo, while exact undo retains
  captured legacy endpoints, relation IDs, timestamps and attributes. Preserved
  caller-owned rollback, facade APIs, import adapters and generated wikilinks.

- *(2026-10-13)* **Relation verification (KRT-37)**: Added canonical endpoint,
  rollback, lifecycle and history regressions plus permanent dependency guards.
  Documented persistence ownership and legacy replay compatibility.

- *(2026-10-13)* **Contextual Help (KRT-87)**: F1 and the Help menu open a
  reusable offline companion for the current control, operation, dialog or panel.
  Browse the manual and related topics with Back/Forward, Refresh context and
  Return to work while preserving drafts, map edits and Focus writing. Search
  and control inspection remain follow-up work in KRT-88.

- *(2026-10-13)* **Help verification (KRT-87)**: Added focused context, draft,
  modal lifecycle and resource-confinement regressions, canonical Help guidance
  and reproducible native Windows evidence capture for all six themes.

- *(2026-10-13)* **Testing**: Updated the two renamed Focus writing test IDs in
  the reviewed inventory, preserving suite memberships and unblocking pre-push
  validation after the KRT-83 toolbar redesign.

- *(2026-10-13)* **Help infrastructure (KRT-86)**: Generate a version-matched,
  offline manual from canonical Markdown during local pre-push and package builds.
  Include stable topic targets, search text, confined local reading and package
  identity checks. Contextual Help controls and the companion viewer remain
  separate follow-up work.

- *(2026-10-13)* **Help verification (KRT-86)**: Added generation, integrity,
  confinement and Qt rendering regressions plus a packaged Help-only probe that
  runs before world initialization. Documented regeneration and retained Windows
  ZIP evidence, with native and human acceptance tracked separately.

- *(2026-10-13)* **Bug (KRT-78)**: Kept event occurrence anchors selectable
  beneath the playhead's drag hit area. Verified disputed zero-anchor navigation,
  uncertainty disclosure and preserved event/playhead dragging across zoom levels.

- *(2026-10-13)* **Testing (KRT-78)**: Bounded presentation-capture event
  processing and explicitly released disposable widgets between probes.

- *(2026-10-13)* **Authoring UX (KRT-78)**: Grouped selected-event and exact-date
  navigation in the existing timeline menu, added revision-aware Event save
  feedback, and clarified local date validation. Reproduced the January input
  mismatch; added persistence/navigation regressions, documentation and visual
  evidence tooling. Native and uncoached acceptance remain pending.

- *(2026-10-13)* **Architecture (KRT-85)**: Documented the task-led Help
  contract, context and keyboard ownership, offline topic registry and finite
  coverage. Linked the design from the UX contents and Linear, with scenario
  review and separate static, human and native acceptance requirements.

- *(2026-10-12)* **Writing-editor presentation (KRT-83)**: Reorganized existing
  commands into a conventional menu row, flat compact formatting strip and
  secondary writing actions. Added command/shortcut tooltips, naturally sized
  Headings and theme-aware, spaced Phosphor carets for Project New and More
  actions. Removed duplicate More writing actions. Bundled the missing official
  SVGs with license/provenance. Renamed the existing Body command Clear Formatting
  without changing its handler, shortcut or editing behavior; preserved the
  centered 760px writing column. Corrected icon-only bounds in the label detector
  while retaining real clipping detection. See docs/ux/evidence/krt83/README.md.

- *(2026-10-12)* **Documentation navigation**: Added the KRT-82 acceptance
  record to the UX documentation contents for strict Sphinx builds.

- *(2026-10-12)* **Native review acceptance (KRT-82)**: Recorded the owner's
  acceptance of the four Windows scale screenshots and issue closure with a
  reduced native review scope. Retained the evidence limits and separate strict
  release-preflight requirements.

### Fixed

- *(2026-10-12)* **Map layer theme lifecycle (KRT-84)**: Replaced an unpaired
  layout-change notification with decoration updates, preventing corrupted layer
  proxy indexes after theme changes and timeline scrubbing. Added selection
  preservation regressions across six palettes with temporal filtering on/off.
  Corrected the source launcher's error message to point runtime crashes to the
  latest session/fault logs and identify potentially stale startup diagnostics.

- *(2026-10-12)* **Consistent supporting actions (KRT-82)**: Unified ordinary
  buttons, toolbar commands and labeled overflow under shared secondary theme
  roles. Enabled text now follows each palette; primary, destructive and quiet
  roles stay distinct. Removed conflicting toolbar/focus styling and synchronized
  the visual vocabulary with Linear. Made activity-rail buttons share a
  content-sized footprint, refreshed the world-view action on live theme changes,
  and right-aligned equal-height inspector Discard/Save controls through narrow reflow.

- *(2026-10-11)* **Compact layouts and local checks (KRT-82)**: Sized inspector
  headers and action rows to their contents, returning spare height to authoring
  bodies and Explorer lists. Kept overflow labels readable within available row
  width. Added a lightweight default audit, streamed reports, exclusive render
  execution and lower Windows priority. Retained exhaustive release coverage.

- *(2026-10-11)* **Action label integrity (KRT-82)**: Added shared font/style
  sizing, responsive action groups and full wrapping form labels. Labeled
  overflow retains original commands and check states; native dialog actions
  stack, and constrained inspectors/settings retain scroll access. Added
  production-widget measurement/reporting and release enforcement for Contract
  1.1/UI-GATE-01. Restored theme-owned native panel/viewport backgrounds and
  selection/pressed colors. Retained the complete simulated matrix and
  before/after evidence. Native Windows screenshot approval remains pending
  and blocks beta/release sign-off.

- *(2026-10-10)* **Writing-tool disclosure state (KRT-79)**: Restored themed
  open/closed arrows for Summary and Draft with AI, exposed expanded state in
  accessible descriptions, and preserved independent panels and unfinished
  inputs. Added keyboard/state tests and retained hashed light/dark captures at
  narrow and normal inspector widths. The user reported human approval on
  2026-10-10; the separate KRT-45 matched comparison remains pending.

- *(2026-10-10)* **Linked events orientation (KRT-77)**: Showed distinct
  Viewing and World Time markers before, between and after linked events,
  including empty lists. Added boundary widget coverage, retired the touched
  legacy color exception, and recorded the user-reported human review pass.

### Changed

- *(2026-10-10)* **UX evidence navigation**: Added the KRT-45 second review
  and KRT-79/KRT-80 evidence pages to the documentation index so strict
  Sphinx builds include the committed review artifacts.

- *(2026-10-10)* **KRT-45 human review evidence**: Recorded the KA-11–20
  video/subtitle review and read-only persistence cross-check, updated the
  benchmark comparison's observed outcomes and evidence limits, and linked the
  focused follow-up issues. Matched human acceptance remains pending.

- *(2026-10-10)* **Entity and Event writing layout (KRT-80)**: Centered
  description, toolbar, source actions and supporting writing controls in a
  readable column that expands in narrow inspectors. Preserved live editor and
  Focus writing behavior, added responsive geometry checks, and recorded
  light/dark native renders with scroll measurements.

- *(2026-10-10)* **Generation retrieval (KRT-68)**: Built retrieval queries
  from the substituted task and selected subject before adding descriptions or
  world context. Prompt Preview and generation now use the same query, limit,
  and identity-aware exclusion; a zero limit skips retrieval. Extended the
  immutable request contract with a legacy fallback and added focused tests for
  long descriptions, preview parity, and disabled retrieval.

- *(2026-10-10)* **Hybrid retrieval (KRT-67)**: Deduplicated lexical and
  semantic hits by world object identity, retained direct mentions within a
  deterministic context budget, and restricted lexical snippets to the active
  model and object type. Excluded the current generation target by ID and
  removed query content from ordinary retrieval logs. Added focused regression
  coverage for identity, thresholds, snippet fallback, and log isolation.

- *(2026-10-10)* **Temporal save rejection diagnostics (KRT-60)**: Added
  correlated, content-free field and source provenance for genuine temporal
  conflicts, manual/autosave origin, and distinct stale or invalid checkpoint
  acknowledgements. Kept editor behavior and undo intact, added focused
  regression coverage, and lowered two reviewed complexity ceilings.

- *(2026-10-10)* **Operation and content-safe diagnostics (KRT-59, KRT-63)**:
  Traced save, undo and redo from queued request through worker outcome and
  stale-result handling with stable IDs, world/target context and duration.
  Defaulted to INFO with an explicit `--diagnostics` mode; summarized Sheet
  Builder chatter, repaired AnalysisPanel history wiring, and kept prompts,
  responses and HTTP bodies out of ordinary logs. Added focused regressions
  and contributor guidance for fields, ownership and retention. Lowered two
  reviewed complexity ceilings.

- *(2026-10-10)* **Persistent failure diagnostics (KRT-61)**: Record uncaught
  Python and Qt callback tracebacks, background-thread failures, relevant Qt
  messages and native fault dumps in a per-process file kept open through
  shutdown. Start capture before application imports and document crash evidence.

- *(2026-10-10)* **Logging reliability (KRT-62)**: Close application-owned
  handlers on reconfiguration, isolate each process's rotating diagnostics and
  opt-in AI audit files, fall back to the user data directory when portable logs
  are unwritable, and suspend writes with throttled retries and a direct failure
  notice when rotation fails. Updated troubleshooting and packaged smoke lookup.

- *(2026-10-09)* **Documentation (KRT-48)**: Registered feature-action
  verification in the published UX index and corrected its screenshot-directory
  reference for strict Sphinx validation.

- *(2026-10-09)* **Visible map feature actions (KRT-48)**: Added labeled
  Feature actions menus in the map toolbar and below the Layers header, with
  creator-language border/path, appearance, journey and visibility-date actions.
  Shared canvas/Layers targeting handles locked and unavailable features,
  keyboard selection, narrow overflow and stale menu/dialog results while
  preserving dated geometry, draft guards and deliberate inspector opening.
  Added 43 regression cases, six-theme rendered evidence and updated map/audit
  guidance; corrected legacy style swatches and isolated Qt render-test lifetimes.

- *(2026-10-09)* **PR #189 push validation (KRT-65)**: Reject dirty checkouts
  and pushed commits that differ from HEAD, including additional refs in one
  push. Added a native hook installer using the selected Python and repaired
  the development guide's code fence.

- *(2026-10-09)* **Local-first verification**: Replaced large repeated remote
  test/type/doc gates with installable pre-push local checks, retaining smoke
  and lightweight policies on GitHub plus manual full-suite fallback. Fixed an
  obsolete KRT-26 test baseline entry, screenshot-script lint, UX evidence
  navigation and developer instructions. Normal pushes now require local checks
  when both Git hooks are installed.

- *(2026-10-08)* **Referenced-object creation (KRT-21)**: Kept map contextual
  Entity/Event creation in the originating task. Object/marker composites and
  placement completion now refresh without hydrating unrelated drafts; legacy
  creation refreshes honor selection intent. Preserved explicit create-and-open,
  context tags, local IDs and playhead dates. Added route audit and regressions
  for drafts, caret/focus, late completion, cancellation, rollback and undo/redo;
  reduced the fallback handler complexity ceiling from 33 to 30. Clarified the
  missing-link creation route and added a theme-aware eye cursor for Alt+Peek
  in Rich/Source, using reliable direct rendering in the shared SVG loader.

- *(2026-10-08)* **Map inspection (KRT-64)**: Feature selection keeps the map
  active and updates only an already-visible inspector in another workspace
  zone. Added a labeled Open in inspector action with narrow-toolbar overflow,
  preserving draft guards and cancelling superseded map navigation. Added pointer
  and workspace regressions, user guidance and six-theme rendered evidence.

- *(2026-10-08)* **Unfinished map edits (KRT-26)**: Added Apply / Keep editing /
  Discard protection for journey and geometry drafts before map/edit replacement,
  affected deletion, world selection, restore and close. Same-map refreshes retain
  drafts; Apply waits for its own acknowledgement, and geometry conflicts retain
  independent vertices with explicit discard/reload recovery. Added regression
  checks, six-theme decisions and assisted modified-draft replay evidence.

- *(2026-10-08)* **Documentation**: Included the timeline investigation and
  implementation evidence in Sphinx navigation, resolving the three missing-
  toctree warnings introduced by the timeline evidence pages.

- *(2026-10-07)* **Timeline temporal meaning (KRT-50/KRT-57/KRT-58)**:
  Separated uncertain occurrence, detached duration length and possible/certain
  presence; preserved uncertainty in collapsed groups and explained uncertain
  navigation anchors after acceptance. Added pinned viewed/world dates, labeled
  solid/dashed time marks, readable future captions and shared toolbar focus.
  Unified paint/hit/packing extents and corrected grouped duplicate zoom.
  Added regression coverage and separate before/after evidence; fresh human
  interpretation remains required before acceptance.
  Fixed startup restoration of a saved nonzero playhead by restoring it after
  timeline consumers initialize; retained the saved value without resetting settings.

- *(2026-10-07)* **Longform gestures and relation drops (KRT-56)**: Kept held
  presses, outline drags and document text selection from navigating inspectors.
  Completed selection preserves the document's pane; Open in inspector provides
  deliberate navigation. Connections drops now stage a directed Connect/Cancel
  draft, reject accidental self-drops, and preserve advanced relation semantics.
  Inspector lists display each relation UUID once across incoming/outgoing rows.
  Added gesture/drop regressions, six-theme rendered evidence and synchronized
  user guidance and authoring contracts; native desktop validation remains open.

- *(2026-10-06)* **Automatic Longform content (KRT-47)**: Restored automatic
  inclusion of all entities/events while persisting deliberate per-document
  exclusions. Add content restores removed entries; undo/redo retains the
  exclusion decision. Read-only publishing/export previews include new content
  without database writes. Added inclusion/restoration regressions and updated
  user guidance and rendered evidence.

- *(2026-10-06)* **Longform authoring (KRT-47)**: Added visible Add content,
  Outline actions and Find routes with responsive overflow. Document removal
  retains world entries and lifts child sections with exact undo; complete world
  deletion requires confirmation and uses existing draft/raster guards. Refresh,
  export and reindex now respect deliberate membership instead of re-adding
  every world object. Registered addition/removal for persisted command history;
  updated documentation, regression membership and six-theme rendered evidence.

- *(2026-10-06)* **Incremental refactoring (KRT-36)**: Added a Ruff-based
  complexity ratchet with persistent hotspot identities, strict improvement on
  executable edits, exact decreasing ceilings, structured reports and safe
  tightening. Integrated it into PR/push quality checks with pinned Ruff;
  strengthened relative-import architecture guards and added a repository agent
  workflow. Removed obsolete complexity suppressions from raster delegators.

- *(2026-10-06)* **Visual vocabulary (KRT-54)**: Added explicit semantic and
  control-state mappings across six themes while preserving their existing
  palettes. Unified authoring controls, neutral Summary/AI actions and mode
  banners, destination-oriented Back labels and typed/unresolved wiki links.
  Theme/target refreshes preserve text, drafts and undo history. Added CI
  visual-policy checks with exact authored-data/legacy exceptions; legacy styling
  must unify or correct on its next touched scope. Published synchronized Linear
  and repository rules, updated agent/review guidance, regression membership and
  normal/narrow rendered evidence.

- *(2026-10-06)* **Writing links (KRT-53)**: Added visible Link to entry…,
  Open link, Peek link and guarded Return to writing, including Focus writing.
  Existing-entry selection preserves labels and identity with one undo step.
  Fixed Source completion, formatted-label whitespace and presentation-only
  mode changes marking drafts dirty. Added save/navigation acceptance coverage,
  collection membership, user guidance and compact/normal theme render evidence.

- *(2026-10-06)* **Entity creation (KRT-14)**: Normal creation now requires
  a deliberate type alongside the name. Common, world-specific and custom types
  remain available; Create stays disabled until both fields are supplied.
  Quick Capture retains its intentional Concept default and editing context.
  Added focused acceptance tests, reviewed collection membership, contract
  mapping and compact/normal rendered evidence.

- *(2026-10-06)* **Documentation examples (KRT-16)**: Used a generic guild
  affiliation in the authoring definitions so the examples stand independently
  of a particular setting.

- *(2026-10-06)* **Authoring definitions (KRT-16)**: Clarified attributes,
  relations and linked mentions in the user manual, with examples of intentional
  coexistence, independent editing and their effects on navigation and Graph
  connections. Linked the guidance from the Wiki editor guide; preserved
  modelling freedom without adding editor explanations or restrictions.

- *(2026-10-06)* **Connection authoring (KRT-22)**: Added inline Connected to…
  capture and Refine relation… in Entity/Event inspectors, with visible Notes,
  grouped date/event boundaries and secondary advanced details. Preserved the
  full relation editor, numeric precision, payloads and independent drafts.
  Connection saves retain prose/caret and select the saved row; serialized
  capture/refinement undo and redo retain relation identity and creation time.
  Added focused acceptance tests, collection membership, contract audit notes
  and reproducible inspector render evidence.

- *(2026-10-05)* **Review evidence cleanup (KRT-45)**: Removed the 26 full-frame
  screenshots containing VS Code at the user's request. Retained source-video
  timestamps, historical capture metadata, transcript and widget diagnostics;
  replaced screenshot links with timecode references.

- *(2026-10-05)* **Inspector human review (KRT-45)**: Recorded the partial
  KA-01–10 v1.2 video/SRT review, eight optimization groups and 26 original
  screenshots with source hashes. Reproduced unselected dropdown wheel mutation
  (KRT-52) and missing Linked events playhead orientation; tracked visible link
  creation (KRT-53) and existing relation/type follow-ups. Updated the comparison
  register with partial outcomes; full human acceptance remains pending.

- *(2026-10-05)* **Cleanup**: Archived the temporary workspace intact under
  ignored local artifacts, preserving baseline archives, benchmark worlds,
  diagnostics and evidence with file-hash verification. Removed tracked scratch
  exports/scripts from the repository and ignored future `tmp/` outputs.
  Updated the KRT-45 baseline locations and cleared regenerable tool caches.

- *(2026-10-05)* **Supporting inspector tools (KRT-45)**: Replaced five large
  supporting rows with small Summary/Draft with AI actions beside the writing
  field and one quiet History & context section. Added purpose captions and
  summary availability feedback; retained concurrent panels, unfinished edits,
  generator settings, nested context and split/return behavior. Fitted the
  existing linked-events document to its content. Added 15 regression cases
  and dark/light, narrow/normal/short render evidence against `7f723d08`.
  Full human acceptance remains pending.

### Added

- *(2026-10-08)* **Northwatch demonstration (KRT-18)**: Added a reproducible,
  portable sample world with changing ruler, descriptions, border and army route;
  preserved uncertain month-only dating and one repairable validation finding.
  Included illustrated map/army assets, a first-session guide, rendered evidence
  and five persistence/atomic-generation tests. Newcomer observation remains pending.

- *(2026-10-05)* **Canonical inspectors (KRT-45)**: Grouped Entity/Event editing
  into Overview, Connections, Details and Media, with tags above Fields/Sheet.
  Added labeled layout navigation and independent World context/Sheet panes
  with live-widget return/reset, transactional relocation and draft retention.
  Improved narrow date/source presentation, toolbar access and light-theme Sheet
  contrast. Preserved temporal save checkpoints; added 40 regression cases,
  production-theme render evidence and the complete capability mapping.
  Preserved the pre-change baseline; full human v1.2 acceptance remains pending.

- *(2026-10-04)* **Human authoring evidence (KRT-46)**: Recorded the first
  KA-01–15 video review with timecodes, evidence limits and Linear follow-ups,
  including unintended numeric edits while scrolling (KRT-49) and timeline
  readability research (KRT-50). Clarified all participant prompts in catalog
  v1.2 while preserving observer checks and the original run's v1.1 context.

- *(2026-10-04)* **Human benchmark setup (KRT-46)**: Revised the video protocol
  to start every run in a new empty world. Supporting groups, events, regions
  and maps are created on camera; retained the seeded assisted audit as separate
  historical evidence and made reset/comparison rules explicit.

- *(2026-10-04)* **Authoring UX safeguards (KRT-46)**: Published the synchronized
  contract, surface audit, new 20-task protocol, and assisted baseline with
  production-theme evidence. Assigned Longform action/deletion and selected-map
  discoverability gaps to KRT-47/48. Added seven regression cases for lossless
  disclosure, local keyboard ownership, and visible narrow overflow access;
  updated suite membership. Human task videos and performance measurement follow.

- *(2026-10-03)* **Icon library (KRT-28)**: Added independent management from
  File → Icon Library, batch import with names and duplicate reuse, search and
  category filters, editable native size and anchor previews, reference-aware
  deletion, and persistent undo. Library edits survive editor cancellation;
  inherited defaults and open map/graph previews refresh without losing drafts.
  Added worker, recovery, failure, restart and rendered Qt verification; preserved
  external world asset roots and refreshed test collection coverage.

- *(2026-10-03)* **World at event (KRT-24)**: Added an Event Editor action
  to inspect the world at the event's saved date while preserving selection,
  World Time, and event drafts. Reused guarded playhead navigation, documented
  date-anchor behavior, and added editor/navigation regression coverage.

### Fixed

- *(2026-10-05)* **Choice wheel navigation (KRT-52, KRT-45 review)**: Unfocused
  relation, date, type and metadata dropdowns scroll their surrounding form
  without changing values or stealing editing focus. Shared controls preserve
  focused wheel editing, editable custom types and popup scrolling. Added 45
  window-delivered regression cases, save/undo checks and before/after diagnostics.

- *(2026-10-04)* **Entity autosave (KRT-51)**: Returned transaction-built comparison
  snapshots with temporal saves, including WikiLink composites, and installed them
  before allowing the next save. Preserved newer drafts, field ownership, caret,
  undo, and genuine conflict detection when background refreshes are delayed.
  Added recovery feedback for incomplete acknowledgements, permanent regression
  coverage, and a recorded rapid-typing check; refreshed test suite membership.

- *(2026-10-04)* **Numeric wheel navigation (KRT-49)**: Unfocused integer and
  decimal inputs pass wheel scrolling to surrounding content without changing
  authored values. Shared controls cover relation metadata/timing, date/duration,
  attributes, map and settings forms, including color scrubbers. Click/Tab focus
  retains deliberate wheel editing; typing and visible arrows remain available.
  Added narrow/normal relation scrolling, metadata save and undo/redo regressions.
  Recorded the control inventory and verification evidence; updated fast-suite
  membership and the test collection baseline.

- *(2026-10-03)* **Map layer visibility controls**: Restore checkbox clicks and
  Space-key toggling in the layer panel while preserving inline feature locks.
  Added mouse, keyboard, and lock-click regression coverage.

- *(2026-10-03)* **Data-trust verification tracking (KRT-44)**: Recorded the
  completed KRT-17 source commit and assigned the remaining packaged Windows
  checklist to KRT-44, preserving the source/package verification distinction.

- *(2026-10-03)* **Persistence boundaries (KRT-33)**: Added strict, thread-owned
  connection access and removed private connection dependencies from production
  callers. Fixed Longform CLI metadata lookup and preserved caller-owned
  transactions across edits, undo and indexing. Added architecture guards,
  rollback/reopen regressions, and documented persistence contracts.

- *(2026-10-03)* **Longform undo and refresh (KRT-33)**: Capture complete metadata
  in command history, restore absent/empty states and extra fields exactly, and
  retain snapshots across restart and redo. Reject malformed metadata before
  mutation. Keep refresh from committing caller-owned transactions; added
  history/restart, legacy-history and two-connection WAL regressions.

- *(2026-10-03)* **Dated raster refresh (KRT-17)**: Resolve reloaded raster
  layers at the existing playhead after snapshot deletion and undo, preventing
  the base image from appearing until the playhead moves. Cover deletion,
  undo and redo with file-backed snapshot data and an unmoved playhead.

- *(2026-10-03)* **Backup and restore safety (KRT-17)**: Include committed WAL
  data in verified backups and safety snapshots. Resolve pending edits, drain
  queued work and stop database clients before offline restoration; preserve
  original data on failure and report the actual recovery outcome.

- *(2026-10-03)* **Portable Markdown exports (KRT-17)**: Copy local images
  beside Longform documents and into note vaults, resolve relation links to
  allocated filenames, prevent filename collisions and preserve previous
  output when publication fails. Updated user guidance and recorded source
  walkthrough evidence, regression coverage and exported verification samples.

- *(2026-10-03)* **Raster snapshot refresh (KRT-17)**: Reload raster layers
  at the current timeline playhead after snapshot deletion and undo/redo,
  instead of showing the base state until the playhead moves.

- *(2026-10-03)* **Entity deletion with raster references (KRT-17)**: Group
  reference removal and entity deletion into one undoable operation, so one undo
  restores the palette connection as well as the entity. Refresh affected map
  metadata and cover cancellation, both deletion choices, undo and redo through
  the queued command pipeline.

- *(2026-10-03)* **Longform local image preview (KRT-17)**: Resolve relative
  description images from the active world directory instead of the process
  working directory. Cover PNG pixels and WebP resource bytes in worlds whose
  paths contain spaces.

- *(2026-10-03)* **Markdown export confirmation (KRT-17)**: Forward document
  options when creating reviewed output, fixing the `'options'` error that
  blocked Longform Markdown exports. Cover the dialog and coordinator path
  with images enabled and disabled.

- *(2026-10-03)* **Legacy world constraints (KRT-43)**: Safely rebuild known
  unversioned marker and tag tables missing foreign keys, after a verified
  recovery backup. Preserve dependent map state, restore deletion cascades,
  reject orphan references, and roll back failed upgrades atomically. Versioned
  worlds retain strict validation; read-only opens do not upgrade.

- *(2026-10-01)* **Dependency authority (KRT-34)**: Consolidated runtime and
  optional dependency declarations in project metadata, generated secondary pip
  inputs, and added CI checks for startup coverage and Windows lock drift.
  Preserved Windows release pins and separated documentation/build tools from
  runtime dependencies; local embeddings are an optional dependency group.

- *(2026-10-01)* **World migrations (KRT-31)**: Added authoritative schema versions,
  an ordered migration ledger, atomic upgrades, and verified WAL-aware recovery
  bundles with undo artifacts. Failed upgrades block editing and report recovery
  details; read-only access never upgrades. Preserved historical schema fixtures
  and documented migration authoring and recovery.

- *(2026-10-01)* **Test suite trust (KRT-32)**: Restored hidden graph/search
  coverage to the canonical test tree, preserved critical-suite membership with
  explicit markers, and added CI guards for misplaced tests, removed test IDs,
  and lost smoke/ci_fast membership with a reviewed collection baseline.
  Documented suite maintenance and made required-asset tests fail instead of skip.

- *(2026-10-01)* **Relation timing (KRT-23)**: Added Starts now and Ends now
  actions with a formatted playhead date preview. Fixed saved manual timing
  reopening as event-bound timing, and preserved opposite boundaries and custom
  relation attributes. Added regression coverage for calendar previews,
  fixed-date round trips, playhead context, and command undo/redo.

- *(2026-10-01)* **Windows packaging**: Updated sentence-transformers to 5.6.0
  with verified distribution hashes to resolve CVE-2026-68770 and unblock the
  beta dependency audit.

- *(2026-09-30)* **Release blockers**: Stopped Longform hydration during window
  shutdown and tied its timer lifetime to the window, with regression coverage
  for pending callbacks and late results. Updated the Windows packaging lock to
  urllib3 2.8.0 to resolve the dependency audit findings..

## [0.19.7]

### Fixed

- *(2026-09-29)* **Release regression**: Kept disclosed date qualification
  controls within narrow event inspectors, updated editor tests for
  day-precision representative times, and stopped repeated application of the
  full application stylesheet during layout cases.
- *(2026-09-30)* **Release regression**: Prevented graph theme updates from
  reaching a shut-down web view; aligned full-regression tests with current
  asynchronous saves, workspace panels, temporal snapshots, and rendered bounds.
- *(2026-09-30)* **Event dates**: Reduced the expanded date field widths so
  narrow inspectors fit with Linux font metrics.
- *(2026-09-30)* **Prompt editor**: Allowed the variable picker to shrink in
  narrow AI sections without widening the event inspector.

### Changed

- *(2026-09-29)* **Testing / CI**: Stop the full regression job at its first
  failure so beta release checks report blockers promptly. Scoped theme tests
  to their widget to avoid repeated application-wide stylesheet refreshes.
- *(2026-09-30)* **Testing / CI**: Scoped responsive toolbar, workspace, and
  theme visual checks to their widgets so full regression avoids global Qt
  restyles.

- *(2026-09-29)* **Release**: Bumped project and application metadata to
  version 0.19.7 and prepared the beta 1 package guidance and release notes.

### Added

- *(2026-09-29)* **Window title**: Displayed the eight-character Git commit
  between the beta version and active world name in development and packaged
  builds, with focused title and build-metadata coverage.

- *(2026-09-29)* **Timeline / Navigation**: Added calendar-aware Go to date
  navigation with exact playhead placement, timeline centering, and unsaved-draft
  handling; documented the action and added dialog and navigation regressions.

- *(2026-09-29)* **Timeline / Temporal**: Unified numeric and authored event
  rendering with zoom-aware precision windows, soft halos, bounded occurrence
  cues, and separate possible and certain duration spans.
- *(2026-09-29)* **Testing / Documentation**: Added visual-grammar and drag
  regressions, the Rhine Tribunal benchmark world, and updated timeline guides.

- *(2026-09-28)* **Chronology**: Added a separate event-centered order editor,
  world-wide rule validation, stable rule identities, and one atomic undoable
  command. Added repair and edge-case coverage for incoming rules, cycles,
  shared transitions, date precision, and impossible order chains.
- *(2026-09-28)* **Documentation / Temporal**: Updated the architecture,
  acceptance checklist, and timeline guide for the separate chronology and
  date-evidence workflows.

- *(2026-09-27)* **Documentation / Temporal**: Aligned event duration, map
  uncertainty, timeline visual grammar, and acceptance guidance with the
  shipped authoring controls and evidence-based rendering.

- *(2026-09-27)* **Temporal authoring completion**: Added separate source claims
  with preferred assertions, chronology controls, explicit occurrence limits,
  relative event boundaries and offsets, and dependency warnings before deleting
  an event anchor. Trajectories expose owner uncertainty. Added an acceptance
  checklist and regression coverage for these authoring paths.

- *(2026-09-27)* **Temporal assertions**: Preserve partial dates, qualification,
  explicit occurrence windows, duration endpoints, and shared event anchors in
  semantic JSON; retain exact legacy dates and precision through save/export/undo
  and timeline moves. Bare ranges require an occurrence-or-duration choice.
- *(2026-09-27)* **Historical state / Graph**: Added shared four-state validity,
  possible effects and field ambiguity, chronological constraints and exclusive
  role analysis, three graph time modes, uncertainty counts/reveal, and stable
  graph layout across playhead-driven edge updates.
- *(2026-09-27)* **Temporal presentation**: Added semantic relation boundary
  choices, map uncertainty cues, separate timeline date-uncertainty outlines,
  and precision-aware import and authoring-context behavior; documented the
  storage contracts and user workflow.

- *(2026-09-26)* **Wiki editor / P1**: Added identity-safe completion for
  duplicate names, exact Markdown Source fallback with round-trip coverage,
  unresolved-link creation actions, and a read-only, theme-aware Peek pane.
- *(2026-09-26)* **Documentation / Release**: Added a wiki editor beta gate
  covering authoring continuity, link identity, Markdown, and documented gaps.
- *(2026-09-26)* **Testing / Wiki editor**: Added regression coverage for link
  identity, Markdown persistence and export, Peek theming and navigation, and
  stale spell-check responses.

### Fixed

- *(2026-09-29)* **Entity creation**: Opened newly created Explorer entities in
  the editor, revealed selections hidden by filters, and guarded unsaved drafts
  before creation. Kept Quick Capture in its source context and added focused
  creation and navigation regressions.

- *(2026-09-29)* **LAN / Authentication**: Allowed valid access codes through
  saturated failed-attempt limits while retaining rate limits for invalid codes;
  added client and global limit regression coverage.

- *(2026-09-29)* **Timeline / Dates**: Removed redundant occurrence prefixes
  and false unknown-date captions for exact days; kept semantic evidence aligned
  with the event marker while dragging.

- *(2026-09-28)* **Editors / Chronology**: Stopped calendar reprojection from
  triggering a false unsaved-date warning, preserved exact legacy dates during
  calendar loading, and made chronology and date-evidence buttons follow the
  active theme.

- *(2026-09-27)* **Timeline uncertainty grammar**: Render possible dates and
  durations on one event track instead of drawing a solid duration from an
  uncertain midpoint. Show a solid interior only for certainly occupied time;
  preserve exact legacy markers. Make duration intent explicit and hide
  fabricated exact end dates derived from uncertain starts.

- *(2026-09-27)* **Temporal authoring / Startup**: Persist the default world
  calendar before sending it to editors. Worlds without an active calendar can
  now save year-only dates without referencing an unavailable temporary ID;
  added worker-to-editor-to-save regression coverage and failed-write checks.

- *(2026-09-26)* **Timeline / Calendar ruler**: Aligned year, month, quarter,
  and week ticks with real calendar boundaries, including leap years, custom
  weeks, year variants, and pre-epoch dates; corrected clock labels near midnight,
  added regression coverage, and updated the timeline guide.
- *(2026-09-26)* **Wiki editor / P1-P2**: Preserved wiki-link targets through
  Body formatting, inserted links without HTML interpolation or nonbreaking
  spaces, and rejected stale LanguageTool results and suggestions without
  replacing live prose during theme or completion refreshes.
- *(2026-09-26)* **World Manager / Usability**: Added explanatory tooltips to
  world actions and regression coverage for their wording.
- *(2026-09-24)* **Wiki editor / P0 reliability**: Kept live Event and Entity
  drafts authoritative through asynchronous saves and temporal refreshes, guarded
  timeline and cross-type navigation before replacing dirty editors, and added
  revision-aware save acknowledgements, selection-preserving detail refreshes,
  and lifecycle regressions.

- *(2026-09-22)* **Workspace / Layout**: Added continuous theme-aware pane and
  workspace frames, rounded corner clearance for tabs, and 4 px hoverable
  separators. Added layout regression coverage across resizing and theme changes.
- *(2026-09-22)* **Editors / Theming**: Kept rich-text formatting labels and
  hover backgrounds readable in light themes.
- *(2026-09-22)* **Editors / Controls**: Kept editable combo-box text centred
  without overriding its embedded editor styling.
- *(2026-09-22)* **Editors / Attributes**: Kept the Add Attribute action fully
  readable at narrow widths and under DPI-scaled fonts, while overflowing the
  secondary action first. Added styled toolbar regression coverage.
- *(2026-09-21)* **Editors / Date input**: Widened hour and minute controls
  so two-digit values and units remain legible beside themed spinner buttons.
  Added a sizing regression test.
- *(2026-09-21)* **Timeline / Navigation and dates**: Made horizontal scrollbar
  travel follow the active zoom while preserving unlimited rebased panning,
  prevented high-zoom integer saturation, and added exact clock times plus
  adaptive calendar context to timeline date displays. Kept dashed event
  guides one screen pixel wide at deep zoom.
- *(2026-09-20)* **Editors / Temporal state**: Made description and attribute
  edits update the baseline or event payload that supplies the visible value,
  with source labels, explicit dated changes and removals, conflict protection,
  undo/redo, and draft-safe playhead navigation.
- *(2026-09-20)* **Editors / UI**: Matched Sheet and related toolbar buttons to
  the theme, kept button labels readable, clarified timeline navigation, and
  preserved focus-writing dimming across pane changes.
- *(2026-09-20)* **Testing**: Added temporal edit and editor regression coverage
  and aligned the legacy auto-refresh test with incremental lore refreshes.

- *(2026-09-18)* **Editors / Focus writing**: Dimmed every visible pane except
  the active editor's pane after panel moves, and kept focus mode open for
  clicks within that pane. Added regression coverage for all four zones.

- *(2026-09-17)* **Performance / Mutation Refreshes**: Replaced competing
  command refreshes with one owner and incremental Event/Entity cache, Explorer,
  timeline, map, completer, and secondary-view updates, while retaining a
  deduplicated full-refresh fallback for undo, redo, and complex commands.
  Unrelated updates and deletions no longer rehydrate the active detail editor.

- *(2026-09-15)* **Performance / Detail Loading**: Batched relation endpoint
  metadata lookups and deferred hidden Graph and Longform hydration, eliminating
  interactive detail timeouts while preserving relation and editor behavior.

- *(2026-09-15)* **Testing / Performance**: Added regression coverage for
  demand-driven panel hydration, bounded metadata queries, payload equivalence,
  missing endpoints, ordering, and entity-first endpoint precedence.

- *(2026-09-14)* **Import / Integrity**: Made failed record batches atomic,
  preserved supplied relation identities, and kept repeated skip-mode imports
  from modifying existing relationships.

- *(2026-09-14)* **Import / Export / Theming**: Applied the active theme to all
  transfer text surfaces and replaced the truncated JSON placeholder with a
  scrollable, editable example action.

- *(2026-09-13)* **UI / Responsive Panels**: Kept action bars compact and
  left-packed, moved secondary Project and Graph actions into overflow, anchored
  checkboxes to the right, and unified inactive button styling.

- *(2026-09-13)* **UI / Compact Layouts**: Prevented empty Project Explorer
  context controls and Visual Lexicon entity and relation rows from consuming
  excess vertical space.

- *(2026-08-29)* **Packaging / CI**: Removed a stale nonexistent PyInstaller
  data path and added source-existence validation before Windows packaging.

- *(2026-08-29)* **Testing / CI**: Removed redundant native WebEngine widget
  traversal from per-test teardown after it caused Linux full-regression
  segmentation faults despite the existing lightweight test stub.

### Changed

- *(2026-09-29)* **Documentation / Workflow**: Aligned solo development
  guidance and the commit skill with lightweight Linear issue tracking.
- *(2026-09-22)* **Settings**: Added an explanatory tooltip for automatic
  wiki-link relation creation.
- *(2026-09-22)* **Documentation**: Updated user guides and README coverage for
  focused writing, dated entity corrections, compact event-date controls,
  current-time navigation, and the current Windows package example.

### Added

- *(2026-09-18)* **Editors / Focus writing**: Added a live, centered writing
  presentation for Event and Entity descriptions with F11 and View menu entry,
  accessible formatting and contents controls, readable workspace dimming,
  and navigation-aware layout restoration.
  Visual QA fixes keep focus controls theme-aware, size the writing column from
  the reading-width preference, and guard reparenting against premature exits;
  leaving focus mode restores field sizing without stealing navigation focus.
  The toolbar action now sits before Bold and stays selected until focus mode
  exits. Added focused regression coverage for layout and control state.

- *(2026-09-18)* **Editors / UX**: Added compact adaptive Event and Entity forms,
  named disclosures with subtle chevrons, tab overflow navigation, split/reset
  actions, and responsive description and action layouts. Event dates now use
  text-first entry with optional structured date, time, and duration controls;
  pending or invalid drafts are protected from autosave and navigation loss.

- *(2026-09-17)* **Performance / Diagnostics**: Added single-profile runs and
  Event/Entity mutation, reload, and timeline-layout measurements, with focused
  regression tests and developer usage guidance.

- *(2026-09-15)* **Performance / Diagnostics**: Added a manually initiated,
  measurement-only large-world suite with isolated deterministic fixtures,
  source and packaged targets, UI/playbar/resource metrics, comparison reports,
  timeouts, tracked/world-data integrity verification, developer documentation,
  and focused regression coverage.

- *(2026-09-14)* **Dates / Import**: Added validated complete date ranges,
  including calendar-aware endpoints, duration conversion, and human-readable
  Paste Lore JSON examples.

- *(2026-09-14)* **Import / Export**: Added one reviewed workflow for lore JSON,
  CSV, TSV, Markdown notes, Longform Markdown, DOCX, PDF, backups, and portable
  worlds with clear format capabilities and limitations.

- *(2026-09-14)* **Import / Export / Safety**: Added multi-source previews,
  spreadsheet column mapping, per-record conflict choices, stale-input checks,
  staged output replacement, persistent import undo/redo, and validated
  `.krakenworld` asset packages.

- *(2026-09-14)* **Documentation / Testing / Packaging**: Added the complete
  user guide, focused transfer service and rendered-dialog coverage, an editable
  full JSON example, and packaged `python-docx` support for Word publishing.

- *(2026-09-13)* **Testing / UI**: Added rendered layout coverage for compact
  context controls, responsive toolbars, right-aligned checkboxes, shared
  inactive styling, and Visual Lexicon rows.

## [0.19.6]

### Changed

- *(2026-08-29)* **Release**: Bumped project and application metadata to
  version 0.19.6.

### Added

- *(2026-08-29)* **Testing / Maps**: Added raster-controller characterization
  coverage for facade delegation, signal forwarding, map lifecycle, temporal
  cache identity, edit-target safeguards, and queued stroke recovery.

- *(2026-08-29)* **Architecture / Testing**: Added AST-based public-API and
  growth-budget guardrails for transitional application choke points.

- *(2026-08-29)* **Workspace / Layouts**: Added a unified four-zone workspace
  shell with movable panel tabs, empty-zone drop targets, semantic panel
  navigation, and versioned layout persistence.

- *(2026-08-29)* **UI / Responsive Actions**: Added priority-aware overflow
  toolbars that preserve primary actions and expose secondary controls through
  a themed menu on narrow panels.

- *(2026-08-28)* **Graph View / Relations**: Added deterministic parallel-edge
  lanes, suppressible generated WikiLink mention noise, and regression coverage
  for full and incremental graph rendering.

- *(2026-08-27)* **Temporal State / Editor**: Added validated Payload v2
  event-to-entity state changes, deterministic resolution, cache invalidation,
  editable relation controls, and end-to-end regression coverage.

- *(2026-08-24)* **Testing / CI**: Added a curated `ci_fast` regression suite
  for pull requests and full coverage regression on nightly, beta-tag, and
  manual workflow runs.

### Fixed

- *(2026-08-29)* **Raster / Pillow**: Removed the deprecated explicit PNG mode
  override while preserving exact 16-bit raster values across encoding.

- *(2026-08-29)* **Testing / Theming**: Repaired compact-date icon refresh
  coverage to emit the theme payload required by the widget signal.

- *(2026-08-29)* **UI / Narrow Panels**: Kept native tab-scroll arrows themed,
  fully sized, and aligned beside tabs instead of overlapping them.

- *(2026-08-28)* **Testing / CI**: Aligned full-regression coverage with
  hardened local hosts, current marker defaults, complete theme palettes, and
  platform-specific title-bar behavior; repaired provider typing checks.

- *(2026-08-27)* **Security / Packaging**: Replaced the end-of-life HTML
  sanitizer, updated vulnerable Windows runtime dependencies, and made a
  hash-pinned audit gate fail release packaging on known advisories.

- *(2026-08-27)* **Packaging / Compliance**: Copied the tracked GPL license
  to the extracted Windows ZIP root under PyInstaller's `_internal` layout.

- *(2026-08-27)* **Temporal State / Security**: Preserved state changes when
  editing relations with unavailable suggestions and escaped stored timeline
  relation content before rich-text rendering.

- *(2026-08-27)* **Temporal State / Editor**: Made new Event relations start
  payloads exactly at the Event date, with regression coverage.

- *(2026-08-27)* **UI / Theming**: Kept long relation editors compact and
  scrollable with reachable approval actions, and applied active Windows theme
  chrome to modal dialogs.

- *(2026-08-24)* **Packaging / Compliance**: Bundled the complete GPL-3.0
  license in the Windows package and enforced it through package-contract
  tests.

- *(2026-08-24)* **Security / Portable Worlds**: Contained attachment
  delete/restore paths within their managed asset directories and rejected
  untrusted Host headers for the embedded longform viewer.

- *(2026-08-24)* **UI / Windows**: Replaced dynamically exposed `ctypes`
  helpers with typed DWM library access for title-bar styling and aligned its
  regression mocks.

- *(2026-08-24)* **Semantic Search / Stability**: Rejected embedding models
  that do not report a usable vector dimension, with regression coverage.

### Changed

- *(2026-08-29)* **Maps / Architecture**: Extracted raster rendering, editing,
  temporal state, and command intent into a dedicated controller behind the
  existing `MapHandler` compatibility facade and documented the strangler
  boundary.

- *(2026-08-29)* **Workspace / Architecture**: Replaced legacy dock widgets,
  dock-state recovery, and packaged default-layout assets with one central
  splitter shell, updated user and developer documentation, and focused
  workspace, persistence, packaging, and responsive-UI regression coverage.

- *(2026-08-27)* **Temporal State / Editor**: Clarified Event-to-Entity
  state-change relations and marked relations that carry effective changes.

- *(2026-08-24)* **CI / Quality**: Made repository-wide Ruff and mypy checks
  required CI gates and aligned developer, commit, and release guidance.

## [0.19.5]

### Changed

- *(2026-08-24)* **Release**: Bumped project and application metadata to
  version 0.19.5.

### Added

- *(2026-08-22)* **Maps / Spatial Context**: Added geometry-aware point,
  path, and region relations plus raster summaries for resolved historical
  features, with bounded evidence and regression coverage.
- *(2026-08-22)* **Maps / Feature Locks**: Added persistent per-feature locks
  for markers, paths, and regions, with layer-tree controls, canvas menus, and
  regression coverage that keep locked features visible but non-interactive.
- *(2026-08-22)* **Maps / Trajectories**: Added a guided second-location
  workflow for new and one-point trajectories, with cursor-led destination
  placement, later-date validation, and atomic apply.
- *(2026-08-21)* **Maps / Path Styling**: Added solid, dotted, short-dash,
  long-dash, and dash-dot presets to path styles while preserving custom
  patterns.
- *(2026-08-21)* **Maps / Marker Icons**: Added a nine-level settlement icon
  catalog from hamlets through metropolises.
- *(2026-08-21)* **Editor / World Context**: Added deterministic, bounded Event
  and Entity context inspectors with navigable chronology, relationships,
  explicit references, public tags, map facts, co-appearances, and omission
  notices.
- *(2026-08-21)* **AI / World Context**: Added independently configurable
  authoritative World Context, exact prompt previews, and review-time guards
  that keep generated Event and Entity descriptions free of explicit dates.
- *(2026-08-20)* **Maps / Marker Icons**: Added stable icon definitions, a
  bundled manifest, icon-default sizing provenance, and human-readable picker
  entries.
- *(2026-08-18)* **Maps / Marker Creation**: Added a searchable marker picker
  with direct Location, typed Entity, and Event creation actions.
- *(2026-08-16)* **Application / Startup**: Added a branded, theme-aware splash
  screen that remains visible until the primary world data reaches the UI.
- *(2026-08-15)* **Maps / Marker Appearance**: Added appearance copy and paste,
  direct marker resizing, editable and resettable icon anchors, and live scale
  and anchor readouts with explicit apply and cancel guidance.
- *(2026-08-15)* **Maps / Marker Icons**: Added portable SVG, PNG, JPG/JPEG,
  and WebP project icons for point markers, with secure world-relative path
  resolution, aspect-preserving raster rendering, and raster-aware styling
  controls.

### Fixed

- *(2026-08-23)* **Timeline / Theming**: Refreshed existing event markers and
  their labels when the active theme changes.
- *(2026-08-23)* **UI / Obsidian Export**: Added transient success and failure
  result modals for single-file and vault exports.
- *(2026-08-22)* **Maps / Trajectory Editing**: Confirmed final-location
  deletion before preparing trajectory removal, and kept small marker motions
  as clicks until a deliberate drag threshold is crossed.
- *(2026-08-21)* **Maps / Trajectories**: Repainted routes immediately when
  Escape deselects their marker.
- *(2026-08-21)* **Maps / Feature Tooltips**: Removed redundant feature type
  and vertex-count details while preserving useful measured geometry facts.
- *(2026-08-21)* **UI / Styling**: Restored the closing selector in the shared
  tool-button pressed-state stylesheet.
- *(2026-08-21)* **Maps / Path Styling**: Replaced the cramped stacked stroke
  width arrows with normal-height text input and full-size decrement/increment
  controls; documented and regression-tested the path styling workflow.
- *(2026-08-21)* **Maps / Historical Context**: Unified dated raster selection
  and resolved moving markers at their historical trajectory positions before
  producing authoritative spatial facts.
- *(2026-08-21)* **Editor / Context Styling**: Kept Context links, expansion,
  backgrounds, and scrolling compact and synchronized with the active theme.
- *(2026-08-20)* **CI / Linting**: Fixed repository-wide Ruff failures in
  documentation and maintenance scripts so the GitHub lint workflow matches
  local verification.
- *(2026-08-20)* **Maps / Marker Icons**: Preserved map coordinates and the
  viewport when switching icons, kept raster and SVG aspect ratios intact, and
  positioned labels from the rendered symbol bounds.
- *(2026-08-18)* **Maps / Marker Sizing**: Kept direct resizing of calibrated
  metric markers from collapsing at 100 m by applying unit-aware size bounds.
- *(2026-08-18)* **Maps / Marker Creation**: Made newly created entities and
  events refresh their exact map after atomic marker placement.
- *(2026-08-18)* **Timeline / Event Creation**: Created standard, map-inline,
  and missing-link events at the current playhead instead of day zero.
- *(2026-08-16)* **Editor / WikiLinks**: Ended manually typed WikiLinks at
  their closing `]]` so subsequent text no longer inherits the link.
- *(2026-08-15)* **Maps / Marker Editing**: Kept resize and anchor handles above
  marker movement, fixed the resize handle to the active icon corner, and made
  label spacing respect off-centre icon bounds.
- *(2026-08-15)* **Maps / Label Rendering**: Kept marker labels stable during
  zoom by reusing their selected slots and deferring collision relayout.
- *(2026-08-15)* **Maps / Marker Labels**: Kept labels adjacent to each
  marker's current rendered edge across map-relative and fixed-screen sizing.
- *(2026-08-15)* **Maps / Feature Deletion**: Fixed path and region layer
  deletion leaving persistent marker geometry that reappeared as `Unknown`.
- *(2026-08-13)* **CI / Prerelease Assets**: Restricted GitHub release uploads
  to the public ZIP and checksum so packaged-smoke report directories cannot
  interrupt publication.

### Changed

- *(2026-08-22)* **Documentation / Testing**: Documented the guided trajectory
  workflow and expanded regression coverage for trajectory creation, deletion,
  and marker drag intent.
- *(2026-08-21)* **Editor / Usability**: Made resizable wiki editor fields
  expand vertically with their parent inspector while retaining their minimum
  usable width.
- *(2026-08-21)* **Maps / Editing UX**: Unified marker placement, path and
  region drawing, vertex editing, marker appearance, and footprint editing
  around Confirm, Cancel, Enter, and Escape without changing their atomic
  persistence paths.
- *(2026-08-21)* **Documentation / Testing**: Updated the map guide and added
  regression coverage for draft validity, picker dismissal, keyboard actions,
  mode exits, and geometry restoration.
- *(2026-08-21)* **Editor / Usability**: Made Event and Entity description
  editors resizable within their parent inspector while preserving a readable
  minimum text width.
- *(2026-08-21)* **Maps / Marker Icons**: Reduced bundled marker default
  diameters from 50 px to 25 px.
- *(2026-08-21)* **AI / Description Policy**: Updated bundled prompts,
  generation review, documentation, and regression coverage so generated
  descriptions omit explicit dates while timeline metadata remains available
  as factual input.
- *(2026-08-21)* **Testing / World Context**: Added builder, worker, stale-result,
  inspector, navigation, prompt, spatial-history, and date-policy regression
  coverage.
- *(2026-08-20)* **Maps / Marker Icons**: Made stable IDs the sole persisted
  icon reference for markers and Visual Lexicon entries, with deterministic
  IDs for imported project icons and catalog-only path resolution at rendering
  boundaries.
- *(2026-08-20)* **Testing / Marker Icons**: Replaced legacy path and command
  coverage with ID-only catalog, picker, rendering, and Visual Lexicon
  regressions.
- *(2026-08-20)* **Testing / Marker Icons**: Added catalog, persistence,
  sizing, anchor, rendering, picker, and viewport regression coverage.
- *(2026-08-18)* **Maps / Marker Sizing**: Simplified point-marker sizing to
  one behavior-and-size control, made direct resize update that same value, and
  set new markers to a 50 px native-map footprint that remains relative to map
  zoom. Updated the map guide and regression coverage.
- *(2026-08-18)* **Timeline / Logging**: Removed the routine timeline zoom
  debug message.
- *(2026-08-18)* **Testing / Maps**: Added picker, duplicate-name, keyboard,
  atomic undo, and refresh regression coverage for marker creation.
- *(2026-08-18)* **Testing / Event Creation**: Added regression coverage for
  preserving the exact playhead date across event-creation paths.
- *(2026-08-16)* **Application / Logging**: Collapsed command-history diagnostics
  into one summary and removed high-frequency resize, refresh, and timeline
  packing messages, with regression coverage for the compact stack record.
- *(2026-08-16)* **Maps / Logging**: Removed repetitive raster-edit shutdown
  messages from routine map interaction logs.
- *(2026-08-16)* **Editor / Typography**: Improved rich-text readability with
  centralized theme-aware body, heading, spacing, line-length, and link styles
  that remain consistent during live formatting and theme changes.
- *(2026-08-16)* **Testing / Editor**: Added typography, rendering, live-format,
  theme-refresh, and manually closed WikiLink regression coverage.
- *(2026-08-16)* **Packaging / Testing**: Bundled the splash artwork in Windows
  packages, exposed canonical release identity metadata, and added startup and
  splash regression coverage.
- *(2026-08-15)* **Documentation / Testing**: Documented marker appearance
  editing and added command, persistence, interaction, anchor, sizing, and label
  regression coverage.
- *(2026-08-15)* **Maps / Marker Sizing**: Point-marker icons now scale with
  their map by default, with per-marker percentage or calibrated metric sizing,
  an optional fixed-screen mode, readable labels, and reliable small-token
  pointer targets.
- *(2026-08-15)* **Maps / Status Bar**: Replaced redundant float timeline
  values with the current fit-relative map zoom factor.
- *(2026-08-15)* **Documentation / Testing**: Updated the map guide and added
  regression coverage for marker sizing, label placement, pointer targets, and
  zoom status.
- *(2026-08-13)* **Documentation / Windows Onboarding**: Replaced source
  launcher instructions for testers with the verified download, checksum,
  extraction, and double-click workflow; kept source launch details in the
  developer guide.
- *(2026-08-15)* **Testing / Map Icons**: Added format, renderer-transition,
  path-containment, and raster-styling regression coverage.
- *(2026-08-15)* **Testing / Feature Deletion**: Added path and region
  regression coverage for persistent deletion and undo restoration.
- *(2026-08-15)* **Testing / Marker Labels**: Added rendered-gap regression
  coverage across map-relative and fixed-screen zoom levels.
- *(2026-08-15)* **Testing / Label Rendering**: Added regression coverage for
  lightweight cached-position refresh without collision recalculation.

## [0.19.4]

### Changed

- *(2026-08-13)* **Release**: Bumped project and application metadata to
  version 0.19.4.

### Fixed

- *(2026-08-13)* **CI / Packaged Smoke**: Increased the bounded executable
  cold-start allowance for hosted Windows runners and retained application and
  PyInstaller diagnostics when the package gate fails.

## [0.19.3]

### Changed

- *(2026-08-13)* **Release**: Bumped project and application metadata to
  version 0.19.3.

### Fixed

- *(2026-08-13)* **Packaging / Windows Extraction**: Shortened the ZIP's root
  directory and added an archive-entry length gate so normal user extraction
  paths remain below Windows' legacy path limit; generalized the clean-VM
  validation record for exact future beta candidates.
- *(2026-08-13)* **CI / Prerelease**: Added an exact-tag manual recovery path
  and explicit GitHub repository context for protected beta publication.

## [0.19.2]

### Changed

- *(2026-08-13)* **Release**: Bumped project and application metadata to
  version 0.19.2.

### Fixed

- *(2026-08-13)* **Packaging / Clean Runner**: Classified the optional SciPy
  compatibility import warning emitted by the hash-pinned PyInstaller hooks.

## [0.19.1]

### Added

- *(2026-08-12)* **Packaging / Windows**: Added a hash-pinned Windows x64
  PyInstaller package pipeline, audited runtime manifest, two-launch packaged
  smoke test, ZIP checksum, protected prerelease workflow, and clean-VM release
  gate.

### Fixed

- *(2026-08-13)* **Packaging / Clean Checkout**: Tracked the offline PyVis graph
  runtime assets required by clean Windows CI builds and classified PyInstaller
  warnings for unused optional SQL drivers.

- *(2026-08-12)* **Packaging / Resources**: Bundled the default layout and
  Longform web assets, excluded development tooling, and added Windows icon,
  version, architecture, and package-content validation.

### Changed

- *(2026-08-13)* **Release**: Bumped project and application metadata to
  version 0.19.1.
- *(2026-08-12)* **Release / Status**: Recognized plain and beta-package Git
  tags without moving the existing `0.19.0` release tag.

- *(2026-08-12)* **Release**: Bumped project and application metadata to
  version 0.19.0.
- *(2026-08-12)* **Tooling**: Updated release checks and bump guidance for the
  centralized runtime version source.

## [0.19.0]

### Added

- *(2026-08-12)* **Analysis / Trust and Actionability**: Added explicit AI
  scopes and request presets, strict repaired JSON contracts, stable evidence
  references and strength, honest coverage states, source navigation,
  session-only comparison and dismissal, stale-report tracking, and Markdown
  and JSON export.
- *(2026-08-12)* **Analysis / Integrity**: Added duplicate relation, wiki-link,
  attachment and map path, finite date and duration, shared temporal-window,
  malformed lifespan, and related out-of-lifespan checks, with optional
  remembered editorial checks.

- *(2026-08-10)* **Map / Temporal Visibility**: Added half-open existence
  windows for markers and vector geometry, calendar-aware validity editing,
  layer-tree awareness and filtering, selectable temporal ghosts, and
  playhead-aware spatial exclusion.

- *(2026-08-10)* **Map / Temporal Geometry**: Added Base plus dated replacement
  geometry for paths and regions, with cached playhead playback,
  calendar-aware state management, working-copy editing, persistent undo, and
  historical spatial-context resolution.

- *(2026-08-09)* **Editor / Context Tags**: Added per-world remembered session
  context tags for interactive entity and event creation, with autocomplete,
  persistent active-state reminders, and explicit enable and disable controls.
- *(2026-08-09)* **Editor / Recovery**: Added a local recovery ledger and
  selective, undoable cleanup for records affected by context tags without
  changing autosave or portable world formats.

### Fixed

- *(2026-08-12)* **Analysis / UI**: Matched result-row selection to the Project
  Explorer, preserved readable themed contrast, and expanded wrapped result text
  without clipping.
- *(2026-08-12)* **Analysis / AI**: Made lore-suggestion string contracts
  explicit and safely normalized numeric dates returned by providers.
- *(2026-08-12)* **Architecture / Stability**: Restored worker-owned database
  access, atomic command and tag persistence, asynchronous semantic search,
  deterministic resource cleanup, and one-way source dependencies.
- *(2026-08-12)* **UI / Maintainability**: Replaced unexplained thresholds and
  hard-coded interface colors with named constants and theme-aware styling.

- *(2026-08-11)* **Map / Styling**: Preserved translucent region fills during
  style edits and kept map-label opacity independent from marker and geometry
  opacity.

- *(2026-08-11)* **Map / Temporal Editing**: Kept layer validity editing open
  while the playhead moves, refreshed property-only layer changes immediately,
  and preserved layer selection and expansion state.
- *(2026-08-11)* **Map / Geometry**: Kept applied base geometry authoritative
  without restart, recovered failed geometry saves, and prevented temporal
  status changes from shifting the map viewport.

- *(2026-08-10)* **Map / Visibility**: Unified manual, inherited, zoom, and
  temporal visibility, kept selected trajectories aligned with their owners,
  and composed layer opacity with future and ghost styling.

- *(2026-08-09)* **Editor / Tags**: Restored normalized tags during entity and
  event update undo, and prevented deferred chip-layout callbacks from outliving
  closed editors and dialogs.

- *(2026-08-09)* **Security / Storage**: Prevented ordinary world manifests
  from redirecting databases through traversal, absolute, drive, UNC, or
  symlink paths, and required local approval for external databases.
- *(2026-08-09)* **Stability / Storage**: Prevented missing approved external
  databases from being silently recreated and added explicit recovery warnings.

### Changed

- *(2026-08-12)* **Analysis / Usability**: Replaced duplicated full lore text in
  result rows with compact previews and labeled, scrollable details and sources.
- *(2026-08-12)* **Documentation / Testing**: Documented the lore master-detail
  workflow and added selection, wrapping, schema, and panel regressions.
- *(2026-08-12)* **Refactor / Maintainability**: Centralized version and shared
  configuration contracts, decomposed oversized UI constructors, and added
  enforceable complexity, public-docstring, magic-value, and dependency gates.
- *(2026-08-12)* **Testing / Quality**: Added transactional command, worker
  boundary, timeline-cache, and architectural regression coverage; verified
  the complete unit, integration, GUI, CLI, security, and reproduction suites.

- *(2026-08-12)* **Documentation / Testing**: Documented scoped advisory
  analysis, evidence, partial failures, stale reports, and instant relations;
  added focused contract, GUI, worker, and integration regressions.
- *(2026-08-12)* **Analysis / Completeness**: Replaced the opaque world-health
  score with transparent 100-point entity and event documentation profiles.
- *(2026-08-12)* **Relations / Temporal Semantics**: Made event-only relations
  explicit instants that follow their source event while preserving invalid
  manual equal-bound intervals.

- *(2026-08-11)* **Map / Temporal Editing**: Separated temporal validity from
  general layer properties with a focused date-range editor and scope-safe
  persistence.
- *(2026-08-11)* **Documentation / Testing**: Documented the separated temporal
  workflow and added dialog-scope, playhead capture, validation, switching, and
  partial-update regressions.

- *(2026-08-11)* **Testing / Map**: Added regressions for region fill channels,
  alpha-preserving style edits, and independent label opacity.

- *(2026-08-11)* **Map / Labels**: Unified point, path, and region labels with
  theme-aware collision placement and emphasized geometry Apply as the primary
  action.
- *(2026-08-11)* **Testing / Map**: Added temporal capture, layer
  reconciliation, geometry cache recovery, viewport stability, and shared-label
  regressions.

- *(2026-08-10)* **Documentation / Testing**: Documented vector-feature
  validity and added resolver, rendering, ghost, filtering, command,
  trajectory, dialog, and spatial-context regressions.

- *(2026-08-10)* **Documentation / Testing**: Documented temporal path and
  region editing, regenerated schema references, and added domain, repository,
  command, coordinator, deletion, playback, and spatial-context coverage.

- *(2026-08-09)* **Testing / Maintenance**: Added context creation, persistence,
  cleanup, database round-trip, and MainWindow coverage, and clarified Pillow
  thumbnail image typing.

- *(2026-08-09)* **Editor / Tags**: Replaced per-tag widgets and the custom
  flow layout with a theme-aware, wrapping model/view chip editor that supports
  keyboard removal, bounded long tags, and scalable bulk loading.
- *(2026-08-09)* **Graph / Accessibility**: Clarified the graph tag filter label
  and added accessible naming and non-mutating filter guidance.
- *(2026-08-09)* **Testing / UI**: Reworked tag-editor regression coverage for
  chip layout, interaction, autocomplete, theme updates, and large tag sets.
- *(2026-08-09)* **Editor / UX**: Improved reading-width wrapping and timeline
  cards, hid internal attributes while preserving them, and refreshed editor,
  tag, and generation styles on live theme changes.
- *(2026-08-09)* **Testing / UI**: Added regression coverage for readable text
  wrapping, timeline navigation, hidden attributes, checked indicators, and
  theme-aware editor controls.
- *(2026-08-09)* **AI / Audit Logging**: Replaced plaintext prompt-response logs
  with versioned per-world JSONL events that link exact prompts and raw model
  replies to review actions, ratings, comments, automatic filtering, and user
  edits for prompt-quality analysis.
- *(2026-08-09)* **Testing / AI**: Added regression coverage for structured
  generation, review, feedback, edit, summary, and per-world audit events.
- *(2026-08-09)* **Documentation / Branding**: Replaced the project logo and
  added it to the generated documentation sidebar.
- *(2026-08-09)* **World Storage**: Added complete world-folder registration,
  advanced external database linking, persisted approval, and revocation.
- *(2026-08-09)* **Documentation / Testing**: Documented portable and external
  storage behavior and added path-redirection, trust, startup, and World Manager
  regression coverage.
- *(2026-08-09)* **Release**: Bumped project and application metadata to
  version 0.18.8.
- *(2026-08-09)* **Tooling**: Added a validated project version-bump skill
  covering release checks, builds, commits, and tags.

## [0.18.8]

### Added

- *(2026-08-09)* **Timeline**: Added optional, persisted event snapping for
  manual playhead drags and ruler clicks using a zoom-independent screen
  distance.
- *(2026-08-09)* **Map / Trajectories**: Added authoritative Timed Locations,
  distance-timed Route points, bulk automatic conversion, and endpoint-driven
  route recalculation.
- *(2026-08-09)* **Map / Trajectories**: Allowed an entity's ordinary marker
  position to be moved before its first trajectory date, while retaining
  trajectory ownership from the first date onward and holding the final
  location indefinitely.
- *(2026-08-09)* **Map / Trajectories**: Added entity trajectory creation,
  playhead-based locations, Travel, derived Stay, explicit Relocation, safe
  route-preserving retiming, opt-in reordering, shift-later timing, and segment
  duration, distance, and average-speed feedback.
- *(2026-08-09)* **Architecture / Trajectories**: Added backward-compatible,
  lazily persisted keyframe UUID and segment-mode metadata while retaining the
  OGC MF-JSON `MovingPoint` payload and preserving unknown properties.
- *(2026-08-08)* **Map / Trajectories**: Added anchored and whole-trajectory
  speed equalization with distance-weighted date previews, calibrated or
  relative speed feedback, and reversible working-copy confirmation.
- *(2026-08-08)* **Map / Trajectories**: Added direct temporal keyframe
  editing through compact calendar controls and explicit playhead copying,
  with live reordering, date feedback, affected-segment highlighting, and
  scoped cancel.
- *(2026-08-08)* **Map / Trajectories**: Added direct spatial trajectory
  editing with draggable keyframes, midpoint insertion, snapping, compact
  Apply and Cancel controls, and focus-independent shortcuts.
- *(2026-08-08)* **Architecture / Trajectories**: Added atomic complete-row
  trajectory replacement, stale-snapshot conflict detection, and persistent
  exact undo and redo through `UpdateTrajectoryCommand`.
- *(2026-08-08)* **Map / Trajectories**: Added stable editable-keyframe values,
  independent snapshot cloning, midpoint-time inference, and validation for
  finite dates, normalized coordinates, and timestamp collisions.
- *(2026-08-03)* **Longform / LAN Sharing**: Added explicit authenticated LAN
  publishing with ephemeral eight-digit access codes and brute-force limits.

### Fixed

- *(2026-08-09)* **Map / Lore**: Used refreshed stored summaries for marker
  tooltips after event and entity changes, and formatted trajectory edit dates
  with the active calendar.
- *(2026-08-09)* **Map / Trajectories**: Reworked the date editor into readable
  summary, constraint, and control rows, with visible playhead dates, inline
  errors, and disabled invalid playhead assignment.
- *(2026-08-09)* **Map / Trajectories**: Prevented the first arrival-node
  selection from resizing the map viewport and visually displacing the marker
  and trajectory by reserving the segment-information row throughout editing.
- *(2026-08-08)* **Map / Trajectories**: Prevented the first keyframe selection
  from resizing the map viewport and visually shifting trajectory nodes, with
  regression coverage for stable edit-session geometry.
- *(2026-08-08)* **Map / Trajectories**: Discarded active trajectory edits
  when switching maps and suppressed ambiguous duplicate trajectory rows from
  playback instead of silently overwriting them.
- *(2026-08-08)* **Map / Trajectories**: Kept trajectory editing controls at
  their content height and collapsed inactive calendar controls so the map
  retains the available workspace.
- *(2026-08-08)* **Map / Trajectories**: Preserved one-keyframe trajectories
  and rejected ambiguous duplicate trajectory rows instead of silently choosing
  or deleting data.
- *(2026-08-03)* **Longform / Security**: Restricted default publishing to
  localhost and made HTTP longform reads unable to modify world databases.
- *(2026-08-06)* **Longform / Security**: Hardened embedded longform publishing
  with Content-Security-Policy headers, sanitized markdown rendering, and
  removed direct LAN shell access token exposure.

### Changed

- *(2026-08-09)* **Documentation / Testing**: Documented timeline event
  snapping and expanded regression coverage for snapping, marker refreshes,
  summary tooltips, calendar-aware trajectory labels, and visual styling.
- *(2026-08-09)* **Architecture / Trajectories**: Replaced compatibility repair
  with strict trajectory metadata v2 and logged removal of incompatible rows.
- *(2026-08-09)* **Documentation / Testing / Trajectories**: Documented automatic
  route timing and strict loading, regenerated schema guidance, and expanded
  domain, repository, coordinator, and map UI regression coverage.
- *(2026-08-09)* **Documentation / Trajectories**: Expanded trajectory
  authoring and playback guidance, clarified Escape priority, and corrected the
  database reference from legacy `[t, x, y]` arrays to MF-JSON plus versioned
  properties metadata.
- *(2026-08-08)* **Cleanup / Trajectories**: Removed legacy Draft and Clock
  modes, hover keyframe gizmos, granular mutation pathways, and obsolete
  command compatibility in favor of the atomic direct editor.
- *(2026-08-08)* **Documentation / Trajectories**: Documented direct route
  editing, explicit playhead date assignment, speed equalization, cancellation,
  and keyboard behavior.
- *(2026-08-08)* **Testing / Trajectories**: Added speed calculation,
  100-keyframe, anchor lifecycle, preview, keyboard, calibrated display, and
  compact-layout regression coverage.
- *(2026-08-08)* **Testing / Trajectories**: Added temporal edit-session,
  coordinator, overlay, shortcut, explicit playhead-copy, cancellation, and
  map-widget regression coverage.
- *(2026-08-08)* **Architecture / Trajectories**: Added isolated edit sessions,
  playback-marker protection, targeted authoritative reloads, and conflict
  handling that prevents external refreshes from overwriting working edits.
- *(2026-08-08)* **Testing / Trajectories**: Added spatial overlay, edit-session,
  coordinator, shortcut, map-widget, worker, and reload regression coverage.
- *(2026-08-08)* **Testing / Trajectories**: Added repository and command
  coverage for metadata preservation, zero- and one-point states, conflicts,
  rollback, snapshot isolation, and persistent history reconstruction.
- *(2026-08-08)* **Testing / Trajectories**: Added focused coverage for
  trajectory snapshot independence, validation boundaries, midpoint inference,
  and documented interpolation clamping behavior.
- *(2026-08-03)* **Testing / Security**: Added authentication, binding,
  read-only database, identifier-validation, and publishing UI regressions.
- *(2026-08-03)* **Release**: Bumped project and application metadata to
  version 0.18.7.

## [0.18.7]

### Added

- *(2026-07-28)* **AI / Summaries**: Added editable and deletable event and
  entity summaries with manual attribution, undoable persistence, and enforced
  30-percent and 150-word generation limits.
- *(2026-07-28)* **AI / Analysis**: Added cancellable, snapshot-based
  background analysis with partial results and capture timestamps.
- *(2026-07-27)* **Explorer**: Added an undoable Delete action to the
  event and entity context menu.
- *(2026-07-26)* **Map / UX**: Added a one-shot Add Marker toolbar tool with click-to-place guidance and Escape cancellation.
- *(2026-07-26)* **Raster / Painting**: Added mode-aware discrete, continuous, and RGBA brush, fill, gradient, sampling, and eyedropper operations with tiled stroke capture.
- *(2026-07-26)* **Raster / UX**: Added explicit Base or dated edit targets, mode-specific controls, accessible tool labels, and visible saving, saved, and failed states.
- *(2026-07-25)* **Map / Raster**: Added aggregate loading, raster asset and query services, reversible command artifacts, layer properties, and dated-state editing.
- *(2026-07-25)* **Documentation**: Added a guide to maps, layers, raster purposes, timeline states, queries, and calibration.
- *(2026-07-22)* **AI / LM Studio**: Added model discovery, separate generation and embedding model selection, connection testing, and per-world AI preferences for OpenAI-compatible local servers.
- *(2026-07-22)* **AI / Security**: Added operating-system keyring storage for provider credentials instead of retaining API keys in application settings.
- *(2026-07-22)* **AI / Task Templates**: Added four intent-based description tasks plus portable per-world custom templates with create, edit, duplicate, and delete workflows.

### Fixed

- *(2026-08-02)* **Map / Keyframes**: Exposed the first-keyframe action for
  selected entity markers while keeping event markers ineligible, with
  regression coverage for canvas and Layers selections.
- *(2026-08-01)* **Map / Theme**: Refreshed locally styled map controls and
  overlays when the active theme changes, with regression coverage.
- *(2026-08-01)* **GUI / Typing**: Corrected dialog, widget, model, graph,
  longform, map, raster, and Qt utility contracts without changing valid UI
  behavior.
- *(2026-08-01)* **Testing / Stability**: Updated coordinator tests for the
  queued invocation helper, isolated embedding tests from their optional
  dependency, and corrected the summary audit fixture.
- *(2026-08-01)* **Editor / Stability**: Made splitter tab drops transactional,
  gave Explorer rows explicit event and entity types, and replaced ambiguous
  timeline graphics-item state with typed ownership.
- *(2026-08-01)* **Production / Typing**: Corrected editor-mixin, parsing,
  backup, provider, raster, command, CLI, and webserver boundary contracts.
- *(2026-08-01)* **AI / Settings Stability**: Validated persisted AI and backup
  settings plus generation prompts at their runtime boundaries, falling back
  safely when stored values are malformed.
- *(2026-08-01)* **Qt / Typing**: Corrected command-history, map-editing,
  sheet-builder, and wiki-editor contracts while preserving runtime behavior.
- *(2026-08-01)* **Stability / Typing**: Typed persisted settings,
  worker-result, editor/gallery, Fast Inject, and map-mixin boundaries without
  changing valid runtime flows.
- *(2026-08-01)* **Qt / Typing**: Restored the native graphics-view scene API,
  centralized typed cross-thread slot invocation, and corrected timeline return
  contracts without changing queued delivery behavior.
- *(2026-08-01)* **CLI / Typing**: Updated backup and attachment commands to use
  the current service and domain-model contracts.
- *(2026-07-31)* **Stability / Typing**: Guarded analysis commands against
  unavailable databases, captured queued navigation selections, and validated
  copied layer trees before mutation.
- *(2026-07-31)* **Startup / Stability**: Validated persisted active-world
  settings before path construction and standardized disconnected repository
  failures through a checked connection accessor.
- *(2026-07-30)* **Import / Export**: Typed import completion, corrected
  failure results, and moved single-item Obsidian database access and file
  generation to queued worker-owned operations.
- *(2026-07-28)* **AI / Summaries**: Reduced over-limit failures with lower
  generation targets, draft-only compression retries, safe sentence-boundary
  fallback, and shorter-source rules without wiki-link constraints.
- *(2026-07-28)* **Editor / Summaries**: Kept newly generated and manually
  edited summaries visible by validating the wiki editor's render cache
  against its current document.
- *(2026-07-28)* **AI / Responsiveness**: Moved model requests off the
  database worker so editing, navigation, and queued database work remain
  available during AI Analysis.
- *(2026-07-28)* **Editor / UX**: Kept description-editor context menus
  opaque by limiting transparent styling to the text viewport.
- *(2026-07-28)* **Wiki / Relations**: Reconciled automatic mentions from
  saved wikilinks using canonical UUID endpoints, removing stale, malformed,
  and duplicate relations instead of appending offset-based rows.
- *(2026-07-28)* **Editor / Formatting**: Reset new paragraphs after headings
  using semantic block state and explicit body insertion formatting.
- *(2026-07-28)* **AI / Testing**: Made prompt-preview coverage headless-safe
  without bypassing real dialog construction.
- *(2026-07-28)* **Stability**: Made LanguageTool, semantic timers, theme
  callbacks, context menus, and Qt widget teardown lifecycle-safe.
- *(2026-07-28)* **Search**: Added accurate indexed, unchanged, and failed
  rebuild totals with monotonic worker and CLI progress reporting.
- *(2026-07-28)* **Map / Layers**: Kept worker-owned layer trees authoritative
  instead of applying stale UI snapshots.
- *(2026-07-26)* **Development / Typing**: Fixed mypy namespace-package discovery and stale window, worker, Qt, and map-mixin contracts, reducing the baseline from 1,217 to 1,017 errors.
- *(2026-07-26)* **Raster / Stability**: Kept Paint active across successful strokes, paused safely on failed saves, and prevented editing a stale raster target.
- *(2026-07-26)* **Map / Layers**: Removed deleted nodes from refreshed layer trees and cleared Paint controls when the selected raster no longer exists.
- *(2026-07-25)* **Map / Stability**: Made map and raster mutations transactional and kept undo and redo stacks unchanged when worker operations fail.
- *(2026-07-22)* **AI / Generation**: Preserved each model's reply structure through review and explicit apply actions for generated event and entity descriptions.
- *(2026-07-22)* **AI / Stability**: Added cancellation and lifecycle guards so stale generation results cannot update closed editors or interfere with application shutdown.
- *(2026-07-22)* **AI / Prompts**: Fixed duplicate version selection, event context labels, unsupported template variables, and unsafe editing or deletion of bundled assets.

### Changed

- *(2026-08-01)* **Testing / Typing**: Cleared the final 175 mypy errors,
  reaching zero errors across 315 source files, and restored all 4,325
  non-slow tests.
- *(2026-08-01)* **Testing / Typing**: Added splitter and Explorer regression
  coverage and reduced the mypy baseline from 306 to 175 errors, leaving no
  errors outside GUI and test modules.
- *(2026-08-01)* **Testing / Typing**: Cleared 196 errors from the selected
  application paths, reducing the mypy baseline from 553 to 357 errors.
- *(2026-08-01)* **Testing / Typing**: Cleared 197 errors from the selected
  application paths, reducing the mypy baseline from 750 to 553 errors.
- *(2026-08-01)* **Testing / Typing**: Added regression coverage for native
  scene access, real queued Qt invocation, and attachment statistics, reducing
  the mypy baseline from 908 to 750 errors.
- *(2026-07-31)* **Testing / Typing**: Corrected provider and import contracts,
  added focused lifecycle regressions, and reduced the mypy baseline from 940
  to 908 errors.
- *(2026-07-31)* **Testing / Typing**: Added malformed-setting and repository
  lifecycle regression coverage and reduced the mypy baseline from 955 to 940
  errors.
- *(2026-07-30)* **Testing / Typing**: Added coordinator and worker export
  regression coverage and removed 24 mypy errors from the project baseline.
- *(2026-07-28)* **Documentation / Testing**: Documented summary compression
  behavior and added regression coverage for targets, retries, legacy prompts,
  short descriptions, and immediate display refresh.
- *(2026-07-28)* **Documentation / Testing**: Documented summary management and
  added regression coverage for limits, retries, editing, deletion, legacy
  data, persistence, and undo.
- *(2026-07-28)* **Testing**: Added regression coverage for AI snapshot
  isolation, cancellation, stale jobs, failure recovery, database
  responsiveness, Qt heartbeats, and safe thread shutdown.
- *(2026-07-28)* **Testing**: Stabilized map-nesting label-overlap coverage
  by keeping the footprint fixture clear of viewport bounds.
- *(2026-07-28)* **Testing**: Added regression coverage for description-editor
  context-menu styling.
- *(2026-07-28)* **Wiki / Architecture**: Made saved descriptions the sole
  writer for system-owned mentions, stored multiple text occurrences in one
  source-target relation, and made automatic rows read-only in manual flows.
- *(2026-07-28)* **Database / Migration**: Normalized legacy relation targets,
  rebuilt derived mentions, enforced endpoint and uniqueness integrity, and
  cleared incompatible persistent undo history and artifacts.
- *(2026-07-28)* **Testing**: Added reconciliation, migration, endpoint,
  single-writer, undo, UI, CLI, and legacy-data regression coverage.
- *(2026-07-28)* **Development / CI**: Made smoke and fast regression jobs use
  cached Python 3.13 dependencies, serial execution, explicit timeouts, and
  always-uploaded test artifacts.
- *(2026-07-28)* **Testing**: Consolidated native INI-backed QSettings
  isolation and expanded lifecycle, progress, styling, and teardown coverage.
- *(2026-07-27)* **Documentation**: Replaced the mixed legacy `docs/` tree with
  canonical user, developer, and reference manuals; moved historical and
  planning material out of the Sphinx source; added deterministic schema
  checks; and made warning-free documentation builds a pull-request gate.
- *(2026-07-27)* **Testing**: Added regression coverage for deleting events and
  entities from the Explorer context menu.
- *(2026-07-27)* **Cleanup**: Removed obsolete generated research documents
  from the published documentation tree.
- *(2026-07-26)* **Testing**: Added regression coverage for marker toolbar toggling, cancellation, and normalized click placement.
- *(2026-07-26)* **Development / Workflow**: Established an incremental no-new-errors mypy ratchet with bounded cleanup thresholds for changed modules.
- *(2026-07-26)* **Testing**: Updated connection-manager fixtures for the worker and analysis coordinator contracts.
- *(2026-07-26)* **Raster / Architecture**: Generalized buffers, patches, commands, and PNG persistence for 16-bit value rasters and straight-alpha RGBA rasters.
- *(2026-07-26)* **Testing**: Added matrix coverage for raster modes and tools, tiled persistence, autosave queues, target selection, layer deletion, and Qt workflow state.
- *(2026-07-26)* **Development / Cleanup**: Normalized imports and removed unused imports across coordinators, colour pickers, spellcheck tests, and map-nesting tests.
- *(2026-07-25)* **Map / Architecture**: Moved map and raster mutations behind worker-owned services and made persisted aggregate state canonical for the UI.
- *(2026-07-25)* **Testing**: Expanded command, threading, layer, raster editing, query, snapshot, and display-mapping regression coverage.
- *(2026-07-22)* **AI / Architecture**: Reworked description generation around typed request, reply, and apply contracts with clearer provider capability handling and cloud providers disabled until configured.
- *(2026-07-22)* **Development / Workflow**: Made a dated `Unreleased` changelog update mandatory before every commit and documented pre-commit baseline metadata.
- *(2026-07-22)* **AI / Task Templates**: Replaced fantasy and length-only presets with genre-neutral create, revise, expand, and condense tasks; applying a selection is now explicit and preserves custom drafts.
- *(2026-07-22)* **Documentation**: Updated AI authoring and template-format guidance for per-world task management and explicit generation review.
- *(2026-07-22)* **Testing**: Added regression coverage for template catalogs, migration, validation, custom CRUD, independent drafts, prompt labels, and exact model replies.

## [0.18.6]

### Added

- *(2026-04-25)* **Map / Nesting**: Phase 1 — data foundation for a master/detail map hierarchy: `MAP_ROLE_MASTER` / `MAP_ROLE_DETAIL` attributes, `SetMapRoleCommand`, `RegisterDetailMapCommand`, and `RemoveDetailMapCommand`; all metadata stored in `Map.attributes` with no schema migration required.
- *(2026-04-25)* **Map / Nesting**: Phase 2 — `MapNestingService` pure-stateless transform & validation service: six-mode registration validator, `detail_to_parent` / `parent_to_detail` affine transforms (Qt y-down convention), and cycle-safe `iter_ancestors` walk.
- *(2026-04-26)* **Map / Nesting**: Phase 3 — `DetailMapFootprintItem` QGraphicsObject: translucent fill with accent-outline polygon overlay on the parent canvas, 4-corner drag-to-scale interactive edit mode, `detail_map_clicked` and `registration_changed` signals.
- *(2026-04-26)* **Map / Nesting**: Phase 4+5 — breadcrumb navigation bar (`set_breadcrumb`, `btn_parent` ↑ button) in `MapWidget`; AI-aware spatial advisory in `SpatialContextBuilder` that resolves nesting context (parent/sibling relationships) when a `nesting_service` is provided.
- *(2026-04-26)* **Map / Nesting**: Phase 6 — thumbnail previews (≤ 512 px, fill-with-crop scaling) rendered inside footprint polygons; footprint visibility toggle in the map overflow menu; smart label layout engine with greedy downward-scan de-overlap, bounds clamping, and zoom-aware scaling.
- *(2026-04-22)* **GUI / Text**: `LanguageToolWorker` async spell and grammar checker via the LanguageTool API; `LTMatch` dataclass for match representation; debounced checking with right-click suggestion menu integrated into `WikiTextEdit`; `SpellCheckSettingsDialog` for user configuration of the LanguageTool endpoint.
- *(2026-04-24)* **Raster**: Value metadata support for raster layers — `raster_image_analysis` now extracts display min/max/unit from GeoTIFF GDAL_METADATA and pixel ranges; `RasterLayerDialog` shows and allows editing of inferred value ranges for continuous layers; `CreateRasterLayerCommand` persists the metadata.
- *(2026-04-21)* **Raster**: Added brush opacity slider to the raster toolbar; opacity is applied after the cached kernel so both hard and feathered brushes share the same blend model; added `circle-half` Phosphor icon.
- *(2026-04-28)* **Import**: Added "Paste JSON" import dialog for importing world data directly from the clipboard, without a file picker.
- *(2026-04-29)* **Embedding**: `PK_SEMANTIC_COMPLETION_ENABLE_EMBEDDING` env var now controls semantic completion embedding; defaults to enabled on all platforms (was Windows-disabled by a compile-time platform check).
- *(2026-04-30)* **Embedding / Stability**: Sentence-transformers runs in an isolated child process on Windows (`SubprocessSentenceTransformersProvider`) to prevent native torch/tokenizers crashes from terminating the Qt process; a one-time preflight probe (`_ensure_semantic_probe`) disables the feature gracefully on failure.

### Fixed

- *(2026-04-30)* **Wiki / Relations**: Fixed `ProcessWikiLinksCommand` deduplication using hardcoded offset `0`; now uses `candidate.span[0]` so distinct wikilink spans to the same target each produce their own `mentions` relation instead of being falsely collapsed.
- *(2026-04-30)* **Wiki / DB**: Added DB migration to remove pre-existing duplicate `mentions` rows and create partial unique expression index `uq_mentions_src_tgt_offset` on `(source_id, target_id, start_offset)` to enforce uniqueness at the database layer.
- *(2026-04-27)* **Map / UX**: Moved breadcrumb navigation to its own row below the main toolbar to prevent label overflow on narrower windows.
- *(2026-04-22)* **Map / UX**: Close vertex editing when a path layer is hidden; previously left dangling edit handles visible on the canvas.

### Changed

- *(2026-04-30)* **Wiki / Relations**: `ProcessWikiLinksCommand` dispatch in `EditorCoordinator` is now gated behind the `SETTINGS_AUTO_RELATION_KEY` setting; wiki-link relation creation only runs when the user has explicitly opted in.
- *(2026-04-25)* **LLM**: Active-map spatial context (map name, bounds, visible markers, and registered detail maps) is now injected into entity/event generation prompts when a map is open in the editor.

### Performance

- *(2026-04-21)* **Raster / Import**: 3–30× faster large raster import via pixel subsampling before k-means colour analysis (capped at 50 K pixels; previously all pixels); a 4K image drops from ~30 s and ~3 GB peak memory to under 0.1 s and ~10 MB.

## [0.17.0]

### Added

- *(2026-04-21)* **Raster / GUI**: Redesigned paint-value selector with `NumericScrubberSpinBox` (press-drag editing), `SwatchGridWidget` for discrete rasters, `GradientScrubberWidget` for continuous rasters, and `RecentValuesStrip` for one-click access to recently-used values.
- *(2026-04-21)* **GUI**: Added reusable color-picker / scrubbing widgets: `NumericScrubberSpinBox`, `GradientScrubberWidget`, `SwatchGridWidget`, `RecentValuesStrip`, `InlineColorPickerPopover`, and `ColorHistoryService` singleton.
- *(2026-04-21)* **Raster / GUI**: Added icon-only buttons (new group, new raster layer) to the map layer panel header using theme-aware SVG icons; added `get_icon_raster_tool_button_style()` to `StyleHelper`.
- *(2026-04-21)* **Assets**: Added 17 new SVG icons to `default_assets/icons/ui_icons/` (camera, chart-bar, drop, eraser, eye, eye-slash, eyedropper, funnel, funnel-x, gradient, note-pencil, paint-brush, paint-brush-broad, paint-bucket, pencil-simple, sliders, trash).
- *(2026-04-19)* **Map**: Enhanced layer management and synchronization in `MapHandler` and related components.
- *(2026-04-17)* **Web**: Overhauled embedded FastAPI longform viewer with redesigned theme-matched UI, include/exclude tag chip filters (ANY/ALL modes), Ctrl+F text search, active TOC highlighting, WikiLink resolution, and `/api/theme` endpoint.

### Fixed

- *(2026-04-21)* **Raster / UX**: Replaced modal `QColorDialog` with non-modal `InlineColorPickerPopover` in the palette editor; synced all paint-value peers to prevent UI feedback loops.
- *(2026-04-19)* **Raster / UX**: Fixed keyboard focus not transferring to the map view on edit start, causing Space key to toggle edit mode off instead of activating hold-to-pan.
- *(2026-04-19)* **Raster / UX**: Fixed edit toggle, passive sample, gradient sub-mode sync, cursor overlay refresh after zoom, and Ctrl+scroll brush resize; fixed Escape key stopping raster editing and resetting the toggle.

### Changed

- *(2026-04-21)* **Raster / Performance**: Cached brush kernels via `@lru_cache(32)` and pre-built colorization LUTs (`_lut` field on `RasterLayerItem`), yielding ~40% speedup on stroke rendering.
- *(2026-04-21)* **Raster / Painting**: Improved brush stroke quality with evenly-spaced dab interpolation (`RASTER_DAB_SPACING_FACTOR`), cosine/gaussian/linear falloff curve options, and per-stroke strength-map blending to eliminate luminosity banding.
- *(2026-04-18)* **Map / Architecture**: Consolidated layer update flow in `MapGraphicsView`, `MapHandler`, and related mixins/models; reduced duplicated state and race conditions during layer add/remove/visibility changes.
- *(2026-04-18)* **Analysis**: Enhanced image analysis to handle unsupported PIL modes with automatic conversion fallback.

## [0.16.0]

### Added

- *(2026-04-14)* **Analysis**: Added Tier 1 Analysis Suite — `WorldValidator`, `TemporalAnalyzer`, and `IntelligenceAnalyzer` services with a tabbed `MainAnalysisPanel` hosting validation, temporal, and intelligence sub-panels; `birth` and `death` relation types added.
- *(2026-04-14)* **Analysis**: Structured lore gap suggestions as typed `ParsedLoreSuggestion` cards with HTML-escaped rendering in a `QTextBrowser`.
- *(2026-04-15)* **Analysis**: Direction-aware SPO notation in prompts, relation list, and RAG context; live direction preview in `RelationEditDialog`; confidence value now extracted from LLM responses instead of hardcoded.
- *(2026-04-11)* **GUI**: Added `EmptyStateWidget` to Event and Entity inspectors with "New Event" / "New Entity" actions wired to the editor coordinator.

### Fixed

- *(2026-04-15)* **Analysis**: Fixed DB connection leak in `RAGService._fetch_relations_for_results`; corrected direction-swap handling and confidence hardcoding in relation inference.
- *(2026-04-16)* **CI**: Resolved ruff lint failures; added Qt system libraries (`libegl1`) to CI test jobs to fix `ImportError: libEGL.so.1` on Ubuntu runners.

### Changed

- *(2026-04-16)* **Analysis / GUI**: Analysis table cells replaced with selectable `AutoHeightTextEdit` widgets; row heights auto-adjust to content; shared `make_text_cell` / `make_html_cell` factories added to `_analysis_utils`.
- *(2026-04-16)* **Architecture**: Moved analysis widgets into a dedicated `src/gui/widgets/analysis/` package for improved modularity.
- *(2026-04-12)* **GUI**: Simplified empty-state handling in entity/event editors; removed redundant `_is_loading` guards and silent exception suppression; worker now signals when a requested item has been deleted.

### Refactor

- *(2026-04-12)* **Commands**: Improved type hints (modern `dict[str, str]` syntax) and docstrings in `BaseCommand`.

### Testing

- *(2026-04-14)* **Tests**: Fixed integration test fixture drift; added `smoke`, `req`, and `bug` markers to `pytest.ini`; added `.github/workflows/tests.yml` with smoke and parallel fast-regression jobs (pytest-xdist); updated `docs/TESTING.md`.

## [0.15.0]

### Added

- **Raster / Map**: Added foundational raster layer support (Phase 1) including 16-bit PNG storage, `MapDataBuffer`, and map-layer node persistence.
- **Raster / Map**: Phase 2 raster editing tools: brush/gradient edits, stroke/paint commands with undo/redo, and a palette editor for discrete layers.
- **Raster / UX**: Probe feedback (floating probe popup), entity palette column, gradient preview, and paint-from-entity picker in the legend.
- **Raster / Features**: Coverage statistics, layer blending, orphan snapshot detection, and playhead-driven temporal snapshot system (temporal rasters).
- **Raster / Analysis**: Cross-layer spatial queries, histogram stretch, auto-colour, and brush presets.
- **Raster / Import**: K-means RGB→gradient recolour and improved import wiring; palette import/export and layer annotations (advanced gradients).

### Fixed

- **Raster / Display**: Preserve passthrough for colour (RGBA) rasters to avoid black tiles and ensure original colours are shown.
- **Raster / UX**: Make brush defaults usable for continuous mode (bump default paint value) and fix visibility/opacity/falloff issues.
- **Raster / Blend**: Resolve broken raster layer blending modes and ensure correct blend-mode persistence and undo handling.
- **Raster / Import**: Fix resampling, colour-map handling, and import-related dialog issues; add integration and GUI tests to prevent regressions.
- **Map**: Behavioral fixes for map widget and raster import, including flood-fill BFS correctness and related test coverage.
- **Raster / Labels**: Correct label precedence and pixel mapping for accurate legend and probe displays.
- **IO**: Restore raster save-to-disk path handling and correct map ID accessor for persisted layers.

### Changed

- **GUI**: Refactor raster legend into a floating overlay with smooth collapse and proper height management; improve legend and layer-panel UX.
- **Map / Query**: Use layer display names in the cross-layer spatial query UI and normalize value→entity mapping handling.
- **Code**: Move inline QSS into `StyleHelper` helpers and refactor `MapLayerPanel` construction to reduce duplication.

### Deprecated

### Added

- *(2026-03-28)* **AI**: Per-world AI audit logging — added per-world `ai_audit_log.txt` support, rating and optional comment fields in generation review dialog, and logging utilities to route audit entries to world-specific audit files.

### Fixed

- *(2026-03-28)* **Map / UI**: Reworked map toolbar and layer panel spacing; fixed destructive button styling and hover states for clearer visual hierarchy.
- *(2026-03-14 → 2026-03-12)* **Raster / Map**: Multiple raster import and map behavior fixes — improved flood-fill, marker deletion validation, non-blocking raster image analysis, resampling defaults, and passthrough handling for color rasters.

### Changed

- *(2026-03-28)* **UI**: Reorganized map toolbar into grouped button sets and moved less-frequent actions into an overflow menu to reduce clutter.
- *(2026-03-12)* **Map**: Centralized inline QSS into `StyleHelper` and refactored `MapLayerPanel` for maintainability and better theme integration.

### Refactor

- *(2026-03-14)* **Map**: Extracted heavy image-processing into `raster_import_helpers.py` and `raster_image_analysis.py` to keep UI threads responsive and improve testability.

### Testing

- *(2026-03-12 → 2026-03-14)* **Tests**: Added and expanded unit tests for raster import helpers, marker deletion validation, map layer visibility caching, animation cleanup, and editor behaviors.

### Documentation / Chore

- *(2026-03-27)* **Chore**: Recorded workspace changes and updated various local settings and test fixtures; several commits updated linting and formatting across the codebase.

## [0.14.1]
- *(2026-03-03)* **Architecture**: Implemented per-world theme persistence and GUI database initialization logic.
- *(2026-03-03)* **Architecture**: Implemented `SummaryService` injection into Event and Entity editors for status management.

### Fixed
- *(2026-03-03)* **Stability**: Hardened `SheetBuilder` with `RuntimeError` guards for height adjustments during layout reloads.
- *(2026-03-03)* **Stability**: Integrated `shiboken6.isValid` checks in `WikiTextEdit` to prevent C++ destruction crashes.
- *(2026-03-01)* **Bug**: Resolved cursor jumping issues in WikiTextEdit and inspectors by normalizing newline handling and suppressing redundant change signals.
- *(2026-03-03)* **UI**: Fixed wiki editor not rerendering on undo when the selected entity or event remains the same.

### Documentation
- *(2026-03-03)* **Docs**: Updated Copilot instructions with destruction safety patterns and Wiki Link relation settings.

## [0.14.0]

### Added
- *(2026-03-01)* **UI**: Added "Clear Formatting" (Body) button to the editor toolbar to reset block and character styles.
- *(2026-03-01)* **Architecture**: Implemented Command-Mediated Cascading Delete to prevent orphaned relations when events or entities are deleted.
- *(2026-03-01)* **UI**: Added descriptive, dynamic tooltips to the Markdown (MD) and TOC editor buttons.
- *(2026-02-28)* **UI**: Implemented editor toolbar in `WikiTextEdit` with formatting actions and view toggles.
- *(2026-02-28)* **UI**: Implemented deterministic hashed section coloring in `WikiTextEdit` to visually differentiate document sections.
- *(2026-02-28)* **UI**: Added Table of Contents (TOC) parsing and navigation to the longform editor.
- *(2026-02-27)* **UI**: Implemented type-based hashed colors in Project Explorer.
- *(2026-02-27)* **UI**: Added 'Type' as a sorting option to the Project Explorer.
- *(2026-02-27)* **Timeline**: Improved playhead stability and UX with ruler scrubbing and enhanced visual feedback.
- *(2026-02-26)* **UI**: Implemented layout saving and merging for Fast Inject templates.
- *(2026-02-25)* **UI**: Enhanced Sheet Builder with WYSIWYG drag-and-drop: semi-transparent ghost widgets, colored insertion lines, and live weight percentage overlays.
- *(2026-02-25)* **UI**: Implemented focus, scroll, and cursor position preservation across autosave reloads in all major editors.
- *(2026-02-25)* **UI**: Added drag-and-drop constraints to prevent invalid drops into Text and Divider rows in Sheet Builder.
- *(2026-02-24)* **UI**: Implemented initial Sheet Builder widget featuring layout serialization, bi-directional dirty signaling, and [!stat] callout support for Obsidian exports.
- *(2026-02-24)* **UI**: Introduced subtle visual indicators (dashed borders) for spacers within the Sheet Builder.
- *(2026-02-23)* **Map**: Implemented dynamic collision-aware label engine for label engine for both map marker labels and keyframe labels.
- *(2026-02-22)* **UI**: Implemented high-fidelity, anti-aliased pill system for `TagPill` and `DragPill` components.
- *(2026-02-22)* **Map**: Implemented themed pill backgrounds with dynamic scaling for map marker and keyframe labels.

### Changed
- *(2026-03-01)* **UI**: Improved TOC navigation to align selected headers at the top of the editor window.
- *(2026-03-01)* **UI**: Increased editor left margin and gutter spacing for improved readability.
- *(2026-02-27)* **UI**: Centralized and customized tooltip timings (1500ms delay, 5s duration) using a global `QProxyStyle`.
- *(2026-02-27)* **UI**: Renamed 'Attribute Key' to 'Attribute Name' for improved user clarity.
- *(2026-02-27)* **UI**: Refined Project Explorer tooltips and updated sort direction buttons with Phosphor icons.
- *(2026-02-25)* **UI**: Standardized Sheet Builder styling and theme adherence using project-standard `StyleHelper` utilities.
- *(2026-02-25)* **Refactor**: Extracted cursor state management into `BaseEditorMixin` to reduce redundancy across Entity and Event editors.
- *(2026-02-24)* **Architecture**: Refactored `AISearchManager` to improve separation of concerns and extracted shared tag synchronization utilities.
- *(2026-02-24)* **Docs**: Enhanced Google-style docstring coverage for `MainWindow`, `DatabaseService`, and `UIManager`.
- *(2026-02-23)* **Map**: Standardized map z-layers to ensure markers always appear above trajectory lines, regardless of layer hierarchy.
- *(2026-02-22)* **UI**: Refined UI based on review recommendations, standardizing component behavior.

### Fixed
- *(2026-03-01)* **Bug**: Fixed tag restoration in delete commands during undo operations.
- *(2026-03-01)* **Bug**: Implemented automatic wiki link validation refresh that updates link colors (red/blue) immediately upon loading entity data.
- *(2026-02-28)* **Stability**: Fixed "deleted C++ object" crash in Tag Editor.
- *(2026-02-26)* **Stability**: Resolved project-wide Ruff linting errors and implemented CI lint workflow.
- *(2026-02-26)* **UI**: Resolved accumulating vertical space issue in Fast Inject template configuration dialog.
- *(2026-02-26)* **Stability**: Added `shiboken6.isValid()` guards to prevent C++ object crashes during theme transitions.
- *(2026-02-26)* **Testing**: Resolved hangs and theme contamination in unit tests.
- *(2026-02-25)* **Stability**: Hardened History Panel with thread-safe snapshot-based signals and deferred database saves to prevent GUI crashes.
- *(2026-02-25)* **Bug**: Fixed multi-attribute resize math and resolved `AttributeError` in Sheet Builder layout logic.
- *(2026-02-25)* **Stability**: Prevented access violations by deferring reloads during active drag-and-drop operations.
- *(2026-02-25)* **Testing**: Updated stale internal tests to align with new coordinator and FACADE patterns.
- *(2026-02-24)* **Stability**: Resolved critical cross-thread segfaults during undo/redo operations and fixed `CompositeCommand` logic to prevent crashes.
- *(2026-02-24)* **Stability**: Resolved "Internal C++ object already deleted" layout crashes by removing dangerous manual item cleanup in `FlowLayout` and adding `RuntimeError` guards to editor event filters.
- *(2026-02-24)* **Bug**: Fixed `SheetBuilderWidget` attribute synchronization bugs and corrected typo in signal blocking logic.
- *(2026-02-24)* **Stability**: Suppressed persistent `QFont::setPointSize` terminal warnings.
- *(2026-02-24)* **Bug**: Corrected drag-to-resize math and suppressed aggressive autosaves during resize operations in Sheet Builder.
- *(2026-02-23)* **Bug**: Fixed ESC key not correctly cancelling Clock Mode or Draft Mode when the map view has focus.
- *(2026-02-23)* **Bug**: Repaired keyframe label collision logic, ensuring labels smoothly dodge obstacles without geometry artifacts.
- *(2026-02-22)* **Bug**: Fixed `DragPill` text eliding issues by calculating constraints dynamically on resize.
- *(2026-02-22)* **Map**: Fixed Z-order overlap where keyframe dots and labels appeared above markers. Implemented dynamic Z-inheritance so trajectory components always sit exactly underneath their parent marker.

### Refactor
- *(2026-02-24)* **Refactor**: Repaired `ProcessWikiLinksCommand` serialization to ensure undo state persistence across sessions.
- *(2026-02-23)* **Refactor**: Hardened Gizmo hit-testing and centralized ThemeManager usage within `MapGraphicsView`.
- *(2026-02-23)* **Refactor**: Removed high-frequency performance debug logging from `TimelineView`.
- *(2026-02-23)* **Docs**: Added comprehensive Google-style docstrings to pill UI components for consistency.
- *(2026-02-24)* **Testing**: Added specialized reproduction stress tests to guard against layout-related object deletion regressions.

## [0.13.5]

### Security
- *(2026-02-19)* **Security**: Updated `Pillow` to `12.1.1` to address CVE-2026-25990 (high-severity vulnerability).

### Added
- *(2026-02-19)* **UI**: Implemented actionable empty states across editors (Longform Editor, MapWidget, Timeline, Unified List).
  - Added primary action buttons (e.g., "Create Document", "New Entity") to empty states for improved onboarding.
  - Ensured consistent button styling and states across all empty state views.

### UI
- *(2026-02-19)* **UI**: Implemented MainWindow with dockable panes and layout persistence.
  - Replaced placeholder widgets with real Explorer, Timeline, Relations, and Editor widgets.
  - Enabled dock nesting, resizing, redocking, and robust splitter configuration.

### Fixed
- *(2026-02-22)* **Stability**: Fixed dock collapse regression by ensuring `reset_layout` consistently positions all docks.
- *(2026-02-21)* **Stability**: Fixed `FastInjectCoordinator` startup crash by deferring manager access.
- *(2026-02-21)* **Bug**: Enforced `DragPill` max width constraint to fix UI layout issues.
- *(2026-02-19)* **Stability**: Fixed widget resize/collapse stability and dock collapse on startup using size policies and validation delays.

### Architecture
- *(2026-02-22)* **Architecture**: Addressed code review feedback, improved comment clarity, and updated `TECHNICAL_AUDIT_REPORT.md` regarding dock collapse fix.
- *(2026-02-21)* **Architecture**: Decomposed `DatabaseService` God Object into `TagRepository` and `MetaRepository`, reducing LOC from 2509 to 1389.
- *(2026-02-21)* **Architecture**: Introduced Dependency Injection (DI) for database repositories with a backward-compatible constructor.
- *(2026-02-21)* **Architecture**: Introduced `AppCoordinator` facade to dramatically reduce `MainWindow` dependencies.

### Refactor
- *(2026-02-21)* **Refactor**: Refactored `ConnectionManager` to use declarative `_connect_batch` registry (1061 to 353 LOC).
- *(2026-02-21)* **Refactor**: Decomposed `MapWidget` into 5 focused mixins (MapDialog, Calibration, Drawing, Trajectory, Layer), reducing LOC by 48%.
- *(2026-02-21)* **Refactor**: Extracted dialog and user-input methods from `MapWidget` into a dedicated `MapDialogMixin`.
- *(2026-02-21)* **Refactor**: Extracted shared editor logic (`set_dirty`, drag-drop) into `BaseEditorMixin` and simplified data loading in editor widgets.
- *(2026-02-21)* **Refactor**: Extracted complex core methods from `GraphBuilder` and `TimelineView`.

### Testing
- *(2026-02-21)* **Testing**: Added 14 new integration tests for decomposed components (`TagRepo`, `MetaRepo`, `DI`, `AppCoordinator`).
- *(2026-02-21)* **Testing**: Fixed graph engine teardown segfaults by mocking `QWebEngineView`, resolving 16 pre-existing test failures.
- *(2026-02-21)* **Testing**: Fixed test teardown errors by adding `QTimer` mock and fixing `QMessageBox` patch targets.
- *(2026-02-21)* **Testing**: Added McCabe complexity lint rule (C901 max-complexity=15) to `pyproject.toml`.
- *(2026-02-19)* **Testing**: Standardized variable naming conventions in UI test files to address review feedback.

### Documentation
- *(2026-02-21)* **Docs**: Introduced comprehensive `TECHNICAL_AUDIT_REPORT.md` and updated it continuously alongside structural improvements.
- *(2026-02-21)* **Docs**: Enhanced docstrings for signals, `MainWindow`, and documented `MapWidget` responsibility groups.

## [0.13.0]

### Added
- *(2026-02-18)* **Map**: Added "No Fill (Transparent)" and "No Border" options to the marker right-click Visual Styling sub-menu.
  - Markers can now have a fully transparent background or no border, persisted via the undo/redo command stack.
- *(2026-02-17)* **Graph**: Added Border Color, Border Width, and Size Scale columns to Lexicon Editor node rows.
- *(2026-02-17)* **Graph**: Extended `_ColorButton` in Lexicon Editor with a "none" state (right-click to clear); displays ∅ symbol with gradient hatching.
- *(2026-02-17)* **Architecture**: Introduced `src/gui/utils/svg_utils.py` with shared SVG inline-style injection utilities (`apply_svg_inline_styles`, `apply_svg_styling_to_data_uri`, `svg_file_to_string`).
- *(2026-02-17)* **Architecture**: Introduced `VisualResolver` service and `style_constants.py` for centralized, cascading visual property resolution across map markers and graph nodes.
- *(2026-02-17)* **Map**: Map markers now respect `_v_border`, `_v_border_width`, and `_v_size_scale` visual attributes; SVG icons are re-styled on attribute change.
- *(2026-02-17)* **UI**: Added unified `IconPickerDialog` shared between Lexicon Editor and Map Editor with Default Icons, Project Icons, and Import from Disk tabs.
- *(2026-02-17)* **UI**: Added "Clear Icon" button in Lexicon Editor to remove an icon and reset entity-type shape.
- *(2026-02-17)* **Assets**: Added `AssetStore.import_icon()` for importing SVG/PNG/JPG icons while preserving the original file extension.
- *(2026-02-17)* **Graph**: Implemented immediate visual feedback in Lexicon Editor; changes to colors, shapes, and icons now update the graph in real-time.
- *(2026-02-17)* **Graph**: Implemented "Cancel" logic for Lexicon Editor to revert changes if the dialog is rejected.
- *(2026-02-17)* **Graph**: Implemented flicker-free incremental graph updates for smoother visualization changes.
- *(2026-02-17)* **Graph**: Implemented view state preservation (zoom/pan) across data reloads.
- *(2026-02-17)* **UI**: Implemented `ProjectIconCard` widget for a modern, card-based interface in the Project Icons tab.
- *(2026-02-17)* **UI**: Added theme-aware icon management with support for removing project icons and clearing lexicon icons.

### Changed
- *(2026-02-18)* **Map**: Removed redundant top-level "Change Color..." marker context menu item (superseded by "Set Fill Color..." in Visual Styling sub-menu).
- *(2026-02-17)* **Graph**: Renamed "Save" button to "OK" in Lexicon Editor to better reflect the immediate nature of the changes.
- *(2026-02-16)* **Map**: Added visual keyframe indicator (8px dot) to markers with trajectories to improve discoverability of temporal data.
- *(2026-02-16)* **UI**: Extended theme-aware `StandardCheckbox` styling to Map Hierarchy (QTreeView).
- *(2026-02-16)* **Assets**: Updated polyline icon to Phosphor 'bezier-curve' variant for better "Path" visualization.
- *(2026-02-16)* **UI**: Implemented `StandardCheckbox` widget for consistent, theme-aware checkbox styling across the application.
- *(2026-02-15)* **Import**: Implemented Markdown import defaults.
  - Automatically uses filename (without extension) as title if YAML title is missing.
  - Defaults type to `generic` (Entity) for valid Markdown files without a specified type.
  - Populates entity description with the body of the Markdown file.

### Fixed
- *(2026-02-17)* **Graph**: Fixed "Image file not found" warnings in Relationship Graph by supporting bundled default icon resolution.
- *(2026-02-17)* **Graph**: Fixed shape revert bug in Lexicon Editor where user-selected shapes were overridden by images.
- *(2026-02-17)* **Graph**: Fixed `AttributeError` in `DataCoordinator` occurring during graph lexicon handling.
- *(2026-02-17)* **Graph**: Fixed regression where edges disappeared during incremental updates by enforcing stable relationship IDs.
- *(2026-02-17)* **Graph**: Fixed entity renames not updating in the graph view by mapping internal properties to presentation layer.
- *(2026-02-16)* **UI**: Removed background color from checked checkbox indicators for cleaner look.
- *(2026-02-16)* **UI**: Fixed checkbox icon visibility issue on Windows by using robust absolute resource paths (`get_resource_path`).
- *(2026-02-15)* **Bug**: Fixed `TypeError` in Markdown import refresh caused by missing `doc_id` in `load_longform_sequence`.

### Refactor
- *(2026-02-18)* **Map**: Removed dead code from `MarkerItem` (`_render_svg_to_pixmap`, `_tint_pixmap`) and cleaned up unused imports.
- *(2026-02-17)* **Graph**: `GraphBuilder.apply_svg_styling` now delegates to shared `svg_utils` module (DRY).
- *(2026-02-16)* **Docs**: Updated `MarkerItem` docstrings to Google style guide.
- *(2026-02-16)* **UI**: Refactored `OnboardingDialog` to use `StyleHelper` and fully support application themes.
- *(2026-02-16)* **UI**: Refactored `EventEditor` and `EntityEditor` to use `StandardCheckbox`, removing redundant manual stylesheet updates.

### Changed
- *(2026-02-16)* **GUI**: Implemented "click empty space to deselect" in Project Explorer, matching behavior of Entity/Event Editor relation lists.

### Deprecated

### Cleanup

## [0.12.0]

### Added
- *(2026-02-14)* **AI**: Added "Summary Temperature" setting (0.0 - 1.0) to control generation determinism.
  - Defaults to `0.3` for consistent, factual summaries.
  - Lower values produce more deterministic output; higher values allow for more creativity.
- *(2026-02-14)* **AI**: Implemented robust settings refresh system; changes to models, providers, and prompt templates now apply immediately without requiring an application restart.
  - `SummaryService` and `LLMGenerationWidget` now listen for `ai_settings_changed` signal.
  - Automatically re-initializes provider connections when API keys or URLs change.

### Fixed
- *(2026-02-14)* **AI**: Fixed "Prompt Editor" autosave not triggering correctly in Settings Dialog.
  - Ensures custom prompt templates are persisted reliably when switching tabs or closing the dialog.
- *(2026-02-14)* **Bug**: Fixed AI summaries not loading on restart by removing `summary_service` guard in `EventEditor`.
- *(2026-02-13)* **Docs**: Corrected opacity slider docstring.

### Cleanup
- *(2026-02-14)* **Architecture**: Removed deprecated `_perform_rag_search` method and unused AI constants from `AISearchManager` to simplify codebase.

### Architecture
- *(2026-02-14)* **Refactor**: Removed backward compatibility hacks in coordinators and standardized usage of `DataCoordinator`.
- *(2026-02-14)* **Architecture**: Continued `MainWindow` decomposition (Phase 1 & 2) by removing passthrough methods and rewiring `ConnectionManager` to access `LongformManager` directly.
- *(2026-02-13)* **Architecture**: Split `map_commands.py` (1,648 lines) into focused functional modules and decomposed `MapGraphicsView` into 5 sub-components for better maintainability.
- *(2026-02-13)* **Architecture**: Decoupled `MapHandler` from dialog management and implemented service locator pattern for `MainWindow` access.
- *(2026-02-11)* **Architecture**: Completed core Hierarchical Layer System (HLS) including themed layer management panel and database persistence.

### Stability
- *(2026-02-14)* **Stability**: Forced full map marker reload on undo/redo operations to ensure visual consistency.
- *(2026-02-14)* **Testing**: Added integration tests verifying undo/redo triggers proper reload signals.
- *(2026-02-13)* **Stability**: Resolved "Layer node not found" race condition via signal-based UI snapshots in database commands.
- *(2026-02-12)* **Stability**: Fixed map visibility overwrite issues by suppressing reloads for background sync and implementing selection persistence.
- *(2026-02-12)* **Stability**: Resolved opacity slider flicker and ensured correct persistence of slider-triggered changes.
- *(2026-02-11)* **Stability**: Integrated global undo/redo support for all layer operations with automatic persistence.

### Map
- *(2026-02-12)* **Map**: Implemented "Triple-Sync" rename logic ensuring bidirectional synchronization between Map Hierarchy and Unified List.
- *(2026-02-10)* **Map**: Constrained map hovertips to a 150px maximum width for improved readability of long descriptions.

### UX
- *(2026-02-12)* **UX**: Improved map interaction by preserving viewport transform across marker and layer reload cycles.


### Added
- *(2026-02-10)* **Map**: Implemented `SnappingManager` for robust map editing.
  - Supports "Vertex Snapping" (nearest point) and "Edge Snapping" (nearest segment) using efficient BSP spatial indexing.
  - Added visual indicators for snap targets (yellow circle for vertices, blue cross for edges).
  - Added toolbar toggle button for snapping.
- *(2026-02-10)* **Map**: Implemented In-Place Entity/Event Creation from Map Selection Dialog.
  - Added `<New Entity...>` and `<New Event...>` options to `UnifiedList` dialogs.
  - Allows creating and linking new items entirely within the map workflow without leaving the context.
- *(2026-02-09)* **Map**: Implemented Line (Path) and Polygon (Region) Features.
  - Added drawing tools for creating multi-point paths (roads, rivers) and closed regions (territories).
  - Features support custom colors, hover tooltips showing area/length, and vertex editing.
  - Integrated with `MapGraphicsView` for seamless creation and manipulation.

### Fixed
- *(2026-02-10)* **UI**: Fixed visual state of toolbar toggle buttons (Snap, Draw Path).
  - Updated `StyleHelper` to correctly target `QPushButton` in toolbar styles.
  - Added specific `:checked` pseudo-state styling to clearly indicate active tools.

### Documentation
- *(2026-02-10)* **Docs**: Added comprehensive research and design notes for mapping enhancements (`docs/design_notes/mapping_enhancements/`).
  - Covered Road Network Strategy, Network Analysis (NetworkX vs QGIS), and Snapping implementation.
- *(2026-02-10)* **Docs**: Added detailed `SNAPPING_MANAGER.md` documentation explaining the spatial indexing and math.



### Added
- *(2026-02-08)* **UI**: Updated `ShortcutManager` and "Keyboard Shortcuts" dialog with new hotkeys (Navigate Link, Choose Relation Type, Deselect) and improved categorization.

### Fixed
- *(2026-02-08)* **Bug**: Fixed duplicate End Date field appearing in the Event Inspector.

### Documentation
- *(2026-02-08)* **Docs**: Completed major documentation overhaul, consolidating 62 legacy files into structured User and Technical guides (API Reference, Testing, Contributing, Architecture).

### Cleanup
- *(2026-02-08)* **Cleanup**: Removed temporary test output files and development-only documentation.

## [0.11.0]

### Added
- *(2026-02-07)* **UI**: Implemented "Drag-and-Drop Relations" from Project Explorer to Editors with visual "Drag Pill" cursor and "Relation Type Picker".
- *(2026-02-07)* **UI**: Added generic "Toast Notification" system using themed Auto-Closing Message Box for non-intrusive feedback.
- *(2026-02-07)* **Map**: Implemented "Drag Overlay" on Map Widget for improved visual feedback during drop operations.
- *(2026-02-05)* **Core**: Implemented comprehensive Global Undo/Redo System with persistence across restarts and specialized "History Panel" dock.
- *(2026-02-05)* **UI**: Added Global Keyboard Shortcuts handler via application event filter for consistent hotkey behavior.
- *(2026-02-03)* **UI**: Implemented "Virtualized List Model" (`QAbstractListModel`) for Unified List, significantly improving performance with large datasets.
- *(2026-02-03)* **UI**: Implemented Async Gallery Loading and Smart Attribute Editing for better responsiveness.

### Fixed
- *(2026-02-07)* **UI**: multiple drag-and-drop regression fixes covering selection state preservation and delayed inspection logic.
- *(2026-02-05)* **UI**: Fixed Project Explorer multi-select checkboxes not persisting correct state during filtering.
- *(2026-02-04)* **Timeline**: Prevented playhead from accidentally moving selected events during scrub operations.
- *(2026-02-03)* **Testing**: Resolved test failures by introducing compatibility layers and ensuring proper Qt library installation.

### Refactor
- *(2026-02-07)* **Refactor**: Refactored UI "Magic Numbers" into constants and fixed duplicate relation creation logic.
- *(2026-02-05)* **Architecture**: Major refactor of Command System to support serialization, timestamps, and composite commands.
- *(2026-02-03)* **Architecture**: Completed comprehensive "UX Audit" refactor including Model/View separation and async timeline layout.

### Documentation
- *(2026-02-07)* **Docs**: Added comprehensive documentation for Drag & Drop and Toast Notifications.
- *(2026-02-05)* **Docs**: Added extensive documentation and research for Undo/Redo system and Code Review reports.


## [0.10.3]

### Added
- *(2026-02-03)* **UI**: Added "Help" menu with "Keyboard Shortcuts" dialog showing all available application shortcuts.
- *(2026-02-03)* **UI**: Implemented progress dialog for JSON import operations providing real-time status feedback.
- *(2026-02-03)* **Scripts**: Added `setup_env.sh` and `validate_env.sh` for automated test environment creation and verification.

### Changed
- *(2026-02-03)* **UI**: Implemented theme-aware styling for timeline elements and "Return to Present" button.
  - Timeline active event borders now use `theme['primary']` instead of hardcoded green (#4CAF50).
  - PLAYHEAD separator uses `theme['primary']`, NOW line uses `theme['accent_secondary']`.
  - "Return to Present" button uses `theme['accent_secondary']` instead of hardcoded blue (#2196F3).
  - Timeline display automatically refreshes when theme changes.

### Fixed
- *(2026-02-03)* **Bug**: Fixed `GenerationContextProvider` reference error in `LLMGenerationWidget`.
- *(2026-02-03)* **Testing**: Resolved theme-related test failures by ensuring complete theme dictionaries in mocks.

### Documentation
- *(2026-02-03)* **Testing**: Added comprehensive test environment setup guide (`docs/TESTING_SETUP.md`) and summary (`docs/TEST_ENVIRONMENT_SUMMARY.md`).
- *(2026-02-03)* **Maintenance**: Created `docs/TODO_TRACKING.md` for technical debt management and tracking.

### Refactor
- *(2026-02-03)* **Code Quality**: Replaced magic numbers with named constants throughout the codebase.
- *(2026-02-03)* **Code Quality**: Completed extensive docstring and type hint improvements (Phase 2).
- *(2026-02-03)* **Cleanup**: Resolved pending TODO comments in `main_window.py` and `unified_list.py`.

## [0.10.2]

### Changed
- *(2026-02-02)* **Core**: Added application version number (v0.10.1) to startup log message.
- *(2026-02-02)* **GUI**: Improved relation list behavior - clicking empty space or an already-selected item now deselects it.
- *(2026-02-02)* **UI**: Added Edit and Remove buttons to Event Editor relation sections (Participants, Locations, Custom Relations) for consistency with Entity Editor.
- *(2026-02-02)* **UI**: Unified destructive button behavior across all editors - Remove buttons now disable when nothing is selected and show warning color when enabled.

### Fixed
- *(2026-02-02)* **Core**: Fixed triplicate startup logging by centralized logging initialization.
- *(2026-02-02)* **GUI**: Fixed relation reselection bug where items could not be reselected after deselection.

### Refactor
- *(2026-02-02)* **UI**: Added explicit `:disabled` state styling for destructive buttons with greyed-out appearance.
- *(2026-02-02)* **UI**: Updated `PrimaryButton` and `DestructiveButton` to dynamically update styles on theme changes.
- *(2026-02-02)* **Refactor**: Applied Sourcery suggestions to widget code - simplified conditionals, used walrus operator, and improved error handling.

## [0.10.1]

### Added
- *(2026-01-29)* **UI**: Implemented global selection sync between Timeline, List, and Inspectors.
- *(2026-01-27)* **UI**: Added "Save as Default Layout" menu action for easier workspace configuration.

### Fixed
- *(2026-02-02)* **UI**: Fixed infinite resize loop and separator rendering issues in Map Dock to prevent layout instability.
- *(2026-01-29)* **Timeline**: Fixed duration bars scaling correctly with zoom level.
- *(2026-01-29)* **Timeline**: Fixed Fit View to include full event durations and respect actual viewport size.
- *(2026-01-29)* **Timeline**: Lowered MIN_ZOOM from 0.0001 to 0.000001 to support massive timelines (up to 40M lore days).
- *(2026-01-29)* **Timeline**: Enforced single event selection (disabled Ctrl+Click multi-select).
- *(2026-01-28)* **UI**: Fixed spinbox up/down arrow visibility in Event Inspector.
- *(2026-01-27)* **Performance**: Optimized calendar calculations with year caching for >50x speedup.
- *(2026-01-27)* **Build**: Fixed gallery image path resolution in portable builds.
- *(2026-01-27)* **Build**: Resolved missing calendar icon in frozen build.

### Changed
- *(2026-01-29)* **UI**: Moved "Reset Layouts" option from "Views" menu to "Layouts" menu for better logical organization.
- *(2026-01-27)* **UI**: Renamed "Imperial Mode" theme and improved theme color control across widgets.

### Refactor
- *(2026-02-02)* **Editor**: Applied Sourcery refactoring suggestions to `LongformEditor`, including walrus operator usage and conditional logic simplifications.
- *(2026-02-02)* **Testing**: Cleaned up code review findings and fixed unit tests to ensure stability after refactoring.

## [0.10.0]

### Added
- *(2026-01-27)* **UI**: Added "Cyberpunk Mode" theme with high-contrast tech-noir neon palette.
- *(2026-01-27)* **UI**: Added "Imperial Mode" with a Grimdark crimson aesthetic.
- *(2026-01-27)* **UI**: Centralized event and entity color control in `themes.json` for all themes.
- *(2026-01-26)* **UI**: Overhauled Longform Search with Ctrl+F support, results highlighting, and dedicated search buttons.

### Changed
- *(2026-01-27)* **UI**: Refined theme-aware color retrieval logic in `StyleHelper`, `EventItem`, and `GraphWidget` to ensure 100% theme adherence.
- *(2026-01-26)* **UI**: Improved consistency of `CompactDateWidget` and `DescriptionEditor` across all themes.
- *(2026-01-26)* **Refactor**: Moved `sqlite3` import to `DatabaseWorker` to ensure proper thread affinity for SQLite objects.

### Fixed
- *(2026-01-26)* **Bug**: Fixed regression where Longform Search bar failed to toggle visibility correctly on Escape or Ctrl+F.
- *(2026-01-26)* **Stability**: Fixed theme compliance for `CompactDateWidget`, `CompactDurationWidget`, and `DescriptionEditor`.
- *(2026-01-26)* **Testing**: Mocked `QMessageBox` in `UnifiedListWidget` tests to prevent hanging in headless environments.

- *(2026-01-24)* **AI**: Implemented `RAGService` with Hybrid Search (Lexical + Semantic) for robust context retrieval.
- *(2026-01-24)* **AI**: Overhauled `LLMGenerationWidget` with RAG context preview and detailed logging.
- *(2026-01-24)* **AI**: Refactored prompt generation to 'Trinity' architecture (Persona-Task-Data).
  - Enforced strict separation and standardized ordering (System Persona + User Task + Data).
  - Renamed 'Templates' to 'Task Templates' and 'Basic Assistant Prompt' to 'Persona'.
  - Added 'Free Text / Custom' and 'Basic Assistant' options for flexible prompt construction.

### Changed
- *(2026-01-23)* **AI**: Standardized template selection logic; all templates are now globally visible across widgets.

### Refactor
- *(2026-01-25)* **Refactor**: Optimized `AISearchManager` and `LLMGenerationWidget` code quality.
  - Applied Sourcery suggestions (walrus operator, optimized if-expressions).
  - Cleaned up unused imports and variables (`rag_content`, `sqlite3`).
- *(2026-01-25)* **Refactor**: Fixed 88-char line length violations and updated docstrings in `AISearchManager`.

### Testing
- *(2026-01-24)* **Testing**: Added verification tests for RAG preview and LLM generation architectures.

## [0.9.0]

### Added
- *(2026-01-21)* **UI**: Implemented multi-selection with checkboxes in `UnifiedListWidget`.
  - Enabled ExtendedSelection mode for Ctrl+Click and Shift+Click support.
  - Checkboxes sync bidirectionally with selection state.
  - Added `items_selected` signal emitting list of `(type, id)` tuples.
  - Confirmation dialog now adapts for bulk deletion (e.g., "Delete 5 items?").
- *(2026-01-21)* **UI**: Added compact date formatting (dd.mm.yyyy - hh:mm) and sorting options to `UnifiedListWidget`.
  - Added `set_calendar_converter()` method for project-aware date display.
  - Entities sort to end when using "Lore Date" sorting (since they have no date).
- *(2026-01-20)* **Core**: Integrated fully functional `DateParser` into `src.core` (migrated from standalone module).
  - Supports natural language dates (e.g., "1st of January"), ISO formats, and relative terms.
  - Implemented `calculate_timestamp` for precise float conversions using the active `CalendarConfig`.
  - Added support for 12-hour AM/PM time parsing (e.g., "12:30 PM") and natural language backtracking.
- *(2026-01-20)* **Import**: Implemented automatic fallback to default Gregorian calendar if no active calendar config exists in DB.
- *(2026-01-20)* **Import**: Added Import Configuration UI with Source Name, Import Mode (Update, Overwrite, Skip), and Dry Run options.
- *(2026-01-20)* **Import**: Implemented robust deduplication logic using `external_id` and `source_name` metadata to prevent ambiguity.

### Fixed
- *(2026-01-21)* **UI**: Fixed stale/ghost selections persisting in `UnifiedListWidget` when items are filtered out or list is repopulated.
- *(2026-01-20)* **Import**: Prevented duplicate relations from being created on JSON re-import by checking for existing relations before creation.
- *(2026-01-20)* **Import**: Resolved "Ambiguous Entity" errors by ensuring import logic checks source metadata before name matching.

### Changed
- *(2026-01-20)* **Cleanup**: Removed temporary debug scripts (`debug_duplicates.py`, `fix_duplicates.py`).
- *(2026-01-20)* **Cleanup**: Removed legacy `src/date_parser_module` in favor of integrated `src.core.date_parser`.

### Refactor
- *(2026-01-20)* **Linting**: Fixed 31+ Ruff linting errors (type hints, unused variables) across 10 files.
- *(2026-01-20)* **Import**: Implemented Two-Pass Import Strategy (Creation -> Linking) to resolve cyclic dependencies and forward references in JSON imports.

### Documentation
- *(2026-01-20)* **Import**: Updated `docs/imports.md` with explicit instructions for LLMs to include time in date strings.

### Testing
- *(2026-01-21)* **UI**: Added `test_unified_list_features.py` with 14 tests covering multi-selection, sorting, and date formatting.
- *(2026-01-20)* **Import**: Added `test_import_forward_refs.py` and `test_import_feedback.py` covering cyclic deps and parsing warnings.

## [0.8.3]

### Added
- *(2026-01-19)* **Import**: Implemented comprehensive JSON import system with GUI and CLI support.
  - `ImportService` for parsing and persisting entities, events, and relations with transaction support.
  - `ImportPreviewDialog` for reviewing import data before committing.
  - "Import Item..." menu action in File menu.
  - CLI import command: `python -m src.app.main import --file <path>`.
  - Comprehensive documentation with JSON schemas (`docs/imports.md`).
  - Unit and integration tests for import functionality.

### Architecture
- *(2026-01-19)* **Import**: Refactored import to run entirely on worker thread.
  - Eliminates multi-connection WAL isolation issues.
  - Single DB connection architecture (worker's db_service).
  - JSON serialization for thread-safe cross-thread data transfer.
  - Auto-refresh events/entities after successful import.
- *(2026-01-19)* **Database**: Added `ensure_fresh_view()` method with WAL checkpoint for visibility guarantees.

### Performance
- *(2026-01-19)* **Timeline**: Optimized `CalendarConverter` with year caching for >50x speedup on high-year date conversions (from >5ms to <0.1ms).
- *(2026-01-19)* **Timeline**: Added performance logging to `drawForeground`, `repack_events`, `fit_all`, and `wheelEvent` for diagnostic monitoring.

### Fixed
- *(2026-01-19)* **AI Search**: Fixed entity/event selection from search results by correcting signal emission in click handlers and replacing non-existent method call with proper `UnifiedListWidget.select_item()` access.
- *(2026-01-19)* **Timeline**: Fixed Fit View to include Playhead and Current Time in the visible range.
- *(2026-01-19)* **Timeline**: Fixed panning clipping by updating Scene Rect calculation to include Playhead/Current Time positions.
- *(2026-01-19)* **Timeline**: Restored large Scene Rect buffer (50M px) for smooth infinite-feeling panning after performance bottleneck was resolved.

### Testing
- *(2026-01-19)* **Timeline**: Added `test_timeline_fit.py` with comprehensive tests for Fit View logic across different scenarios.
- *(2026-01-19)* **Import**: Added `test_import_service.py` and `test_db_isolation.py` for import validation.

## [0.8.2]

### Refactor
- *(2026-01-19)* **Coordinators**: Major architectural refactor extracting logic from `MainWindow` into dedicated coordinators: `NavigationCoordinator`, `TimeCoordinator`, and `FastInjectCoordinator`.
  - Reduced `MainWindow` size by ~1000 lines, improving maintainability.
  - Enforced public API surface (properties/methods) for better encapsulation and testability.

## [0.8.1]

### Stability
- *(2026-01-18)* **Review**: Completed extended code review of 162 files, covering Service, App, and Repository layers.
- *(2026-01-18)* **Exceptions**: Resolved 34 bare exception handlers across critical service and GUI modules to improve error visibility.
- *(2026-01-18)* **Signals**: Fixed duplicate signal definitions in `EntityEditorWidget` that could cause connection ambiguity.

### Testing
- *(2026-01-18)* **Coverage**: Increased overall test coverage from 61.2% to 70.5% (+9.3% improvement).
  - Added 9 new test files covering Core, Services, and App modules.
  - Achieved 94.7% coverage for core business logic.
- *(2026-01-18)* **Bug**: Fixed `test_shutdown.py` to properly mock `QSettings` during application termination.

### Refactor
- *(2026-01-18)* **Logging**: Replaced direct `print()` statements in `entry.py` with standard library `logging`.

### Architecture
- *(2026-01-18)* **Audit**: Validated threading (DatabaseWorker), Command patterns, and Repository abstraction layers.

## [0.8.0]

### Added
- *(2026-01-18)* **Fast Inject**: Implemented comprehensive "Fast Inject" system for rapid entity/event creation with template support.
  - Hybrid UI with dynamic sub-rows for mixed-content variables and real-time preview.
  - Core command system for undo/redo support of bulk injections.
  - Support for custom template injection and variable resolution.
- *(2026-01-18)* **Calendar**: Implemented Gregorian defaults and algorithmic leap year rules.
  - Added "Leap Rules" configuration to `CalendarConfigDialog`.
  - Updated `CalendarConverter` with weekday name calculation and 1-based month indexing.

### Refactor
- *(2026-01-18)* **Style**: Standardized docstrings across the entire codebase using `docformatter` (88 char wrap).

### Documentation
- *(2026-01-18)* **Fast Inject**: Added `docs/FAST_INJECT.md` with system architecture and usage guide.

## [0.7.0]

### Added
- *(2026-01-18)* **CLI**: Implemented comprehensive tool suite (`src.cli`) for Backups, Graph management, Obsidian export, and Trajectories.
- *(2026-01-18)* **Feature**: Implemented auto-refresh for Longform Editor to sync with external data changes.
- *(2026-01-16)* **Feature**: Implemented `GenerationReviewDialog` for reviewing and editing LLM output before acceptance.
- *(2026-01-16)* **Feature**: Enhanced `LMStudioProvider` to handle reasoning tags (e.g., `<think>`, `<scratchpad>`) and improve response parsing.
- *(2026-01-16)* **Feature**: Added template-based prompt system with few-shot examples for LLM generation.
- *(2026-01-15)* **Feature**: Implemented AST-based cursor synchronization for `WikiTextEdit` to preserve cursor position between views.
- *(2026-01-13)* **Feature**: Implemented Autocompletion for Tags, Attribute Keys, Relation Types, and Entity Types.
- *(2026-01-13)* **Feature**: Implemented Robust Autosave system with "Smart Updates" to prevent cursor jumps.

### Stability
- *(2026-01-18)* **Layout**: Hardened layout restoration to prevent crashes from off-screen windows and corrupted state.
- *(2026-01-18)* **Logging**: Added diagnostic logging to `UIManager` and `GraphWidget` for visibility troubleshooting.
- *(2026-01-15)* **Qt**: Implemented comprehensive Qt layout hardening with signal connection validation.

### Architecture
- *(2026-01-16)* **Prompts**: Implemented versioned prompt template system with YAML metadata and Jinja2-style syntax.
- *(2026-01-15)* **Initialization**: Refactored `MainWindow` initialization to three-phase pattern to eliminate race conditions.
- *(2026-01-15)* **Layout**: Implemented deferred layout restoration with three stages for improved startup performance.
- *(2026-01-15)* **Management**: Created `WidgetRegistry` class for centralized widget lifecycle management.

### Testing
- *(2026-01-18)* **CI**: Configured offscreen Qt platform for reliable headless CI testing.
- *(2026-01-17)* **Coverage**: Increased test coverage from 61% to 70% with comprehensive unit tests for core modules and services.

### UX
- *(2026-01-13)* **Graph**: Stabilized Graph View layout by enforcing a deterministic physics seed.

### Fixed
- *(2026-01-18)* **Graph**: Restored "Close" capability for Graph Dock and improved widget stability.
- *(2026-01-17)* **Testing**: Fixed Windows platform-specific test failures in `test_backup_config.py`, `test_asset_store.py`, and `test_paths.py`.
- *(2026-01-17)* **Bug**: Fixed asset store entity→entities pluralization and added `img_`/`thumb_` prefixes.
- *(2026-01-16)* **Bug**: Fixed dirty state loop in Entity Editor where editor became marked as modified immediately after loading.
- *(2026-01-15)* **Bug**: Fixed `WikiTextEdit` formatting issue where `Ctrl+4` did not reliably revert text.
- *(2026-01-14)* **Bug**: Fixed cursor jumping to start of document on autosave in `WikiTextEdit`.
- *(2026-01-13)* **Bug**: Fixed `AttributeError` in `MainWindow` when opening AI Settings dialog.
- *(2026-01-13)* **Graph**: Fixed offline graph rendering by bundling PyVis templates and local assets.

### Refactor
- *(2026-01-18)* **Linting**: Resolved project-wide Ruff linting errors and formatting issues.

### Documentation
- *(2026-01-18)* **CLI**: Added `docs/cli.rst` with auto-generated API reference.
- *(2026-01-18)* **Graph**: Added comprehensive Google-style docstrings to `GraphWidget`.
- *(2026-01-16)* **Docs**: Added comprehensive LLM integration review document (`docs/LLM_REVIEW_SUMMARY.md`).
- *(2026-01-13)* **Design**: Updated `Design.md` to reflect v0.7.0 changes and portable world model.
- *(2026-01-12)* **Docs**: Updated `README.md` for latest features.


## [0.6.0]

### Added
- *(2026-01-12)* **Feature**: Implemented complete Backup System with auto-save, retention policies, and integrity verification.
  - Added `BackupSettingsDialog` for runtime configuration of intervals and locations.
  - Integrated "Backup & Restore" menu with options for manual creation and folder access.
  - Implemented `BackupService` with automated background processing and robust error handling.
- *(2026-01-11)* **Docs**: Added comprehensive internal documentation for the Backup system.
- *(2026-01-11)* **Docs**: Standardized schema documentation and fixed missing title in `LICENSE.md`.
- *(2026-01-11)* **Feature**: Introduced Interactive Graph Visualization system.
  - Added `GraphWidget` and `GraphWebView` for PyVis/vis.js integration.
  - Added `GraphDataService` for efficient relationship graph calculation.
  - Features: Fluid zoom/pan, node dragging, and double-click navigation.
  - Integrated filtering via `GraphFilterBar` for Tags and Relationship types.
- *(2026-01-11)* **Feature**: Implemented Graph View Auto-Update. The graph now automatically refreshes relationships and nodes when data changes in the application.
- *(2026-01-11)* **Feature**: Implemented Graph Filtering Logic. The filter panel now correctly populates with available Tags and Relation Types fetched from the database.
- *(2026-01-11)* **Architecture**: Decoupled `DataHandler` from UI focus control to prevent background data refreshes from stealing user focus.
- *(2026-01-11)* **Feature**: Implemented full Theme Integration for Graph View, enabling dynamic color updates and background synchronization with the application theme.
- *(2026-01-10)* **Feature**: Implemented "Dulling Future Markers" for temporal visualization. Markers in the future relative to the playhead are now rendered with reduced opacity (0.7) and desaturated colors (80% saturation), while past/present markers remain vivid.
- *(2026-01-10)* **Architecture**: Migrated trajectory storage to OGC MF-JSON format for geospatial interoperability.
  - Added `geojson>=3.0.0` dependency.
  - Added `keyframes_to_mfjson()` and `mfjson_to_keyframes()` serialization helpers.
  - Added `_migrate_trajectories_to_mfjson()` for automatic one-time data migration on DB connect.
  - Structure: `{"type": "MovingPoint", "coordinates": [[x,y],...], "datetimes": [t,...]}`.
- *(2026-01-10)* **Feature**: Implemented persistent "Clock Mode" indicator with a toolbar status label and an interactive map overlay banner.
  - Added keyboard shortcuts: `Esc` for cancel and `Enter`/`Return` for commit.
  - Added `WaitCursor` feedback when entering Clock Mode.
- *(2026-01-10)* **Feature**: Integrated a comprehensive progressive disclosure system for map UX.
  - Added `OnboardingDialog` for first-time keyframe creation guidance.
  - Added a subtle pulsing animation (1.1x scale, 3 loops) for trajectories on first load to improve discoverability.
  - Added one-time 💡 hover hint tooltips for keyframes.
- *(2026-01-10)* **Feature**: Implemented Playhead Persistence, saving state on drag release, stop, and exit.
- *(2026-01-10)* **Feature**: Implemented "Draft Mode" (Amber) for transient marker states with visual snap-back on selection change or scrubbing.
- *(2026-01-10)* **UX**: Enhanced keyframe interaction with `SizeAllCursor` in spatial mode and optimized gizmo icon spacing for better click precision.
- *(2026-01-09)* **Feature**: Implemented keyframe deletion support and hardened trajectory precision.
  - Added context menu for keyframes with "Edit Keyframe..." and "Delete Keyframe" options.
  - Hardened trajectory calculation by rounding to 4 decimal places to prevent float precision drift.
  - Added description/tooltip support for markers, pulling from cached entity/event data.
- *(2026-01-09)* **Refactor**: Improved TimelineView code quality with 10 helper extractions and 18 new tests.
- *(2026-01-06)* **Feature**: Implemented live mouse coordinate display showing Normalized (0-1) and Real-World (Kilometers) values.
- *(2026-01-06)* **Feature**: Added GIS-style `ScaleBarPainter` with automatic unit selection and configurable map width via settings dialog.
- *(2026-01-06)* **Feature**: Added `moving_features` table for temporal map data with `ON DELETE CASCADE` on marker FK.
- *(2026-01-06)* **Architecture**: Introduced `MapCoordinateSystem` class for bidirectional normalized/scene coordinate handling.
- *(2026-01-06)* **Architecture**: Added OpenGL viewport support (`KRAKEN_NO_OPENGL` env var for software fallback).
- *(2026-01-06)* **Testing**: Added `test_map_graphics_view.py` covering coordinate signal behavior and bounds checking.
- *(2026-01-06)* **Testing**: Added ON DELETE CASCADE test for `moving_features.marker_id` FK.

### Fixed
- *(2026-01-12)* **Bug**: Fixed persistent bug where Project Explorer filter state (tags) was lost upon item save/reload.
- *(2026-01-12)* **Bug**: Fixed Project Explorer selection incorrectly jumping to random items when the selected item becomes filtered out.
- *(2026-01-12)* **Stability**: Fixed Windows-specific AppData path virtualization issues for Microsoft Store Python installations.
- *(2026-01-12)* **Stability**: Implemented `SafeRotatingFileHandler` to resolve "file in use" errors during log rotation on Windows.
- *(2026-01-11)* **Bug**: Fixed editor focus jumping to Entity Inspector when saving an Event.
- *(2026-01-11)* **Bug**: Fixed stale graph selection and camera reset issues on data reload.
- *(2026-01-11)* **Bug**: Improved Graph View focus restoration reliability after stabilization.
- *(2026-01-10)* **Bug**: Fixed onboarding dialog triggering incorrectly during keyframe movement.

### Changed
- *(2026-01-12)* **Refactor**: Encapsulated advanced filtering logic within `UnifiedListWidget`, removing dependency on `MainWindow` logic.
- *(2026-01-11)* **Refactor**: Centralized global selection logic in `MainWindow` to synchronize Project Explorer, Graph, and Editors.
- *(2026-01-10)* **UX**: Removed legacy background circle from map markers for a cleaner aesthetic.
- *(2026-01-10)* **Refactor**: Refactored `MapWidget` mode indicator to support Normal, Clock, and Draft modes.
- *(2026-01-10)* **Refactor**: Refactored `KeyframeItem` to `QGraphicsObject` for `QPropertyAnimation` support.
- *(2026-01-06)* **Refactor**: Refactored `MapWidget` toolbar to use styled `QPushButton`s for theme consistency.
- *(2026-01-06)* **Refactor**: Extracted drop handling and context menu logic in `MapGraphicsView`.
- *(2026-01-04)* **Tooling**: Improved changelog workflow to analyze full commit messages, not just headers.

## [0.5.0]

### Added
- *(2026-01-01)* **CLI**: Added `--reset-settings` flag to `launcher.py` to clear persistent application settings.
- *(2026-01-02)* **CLI**: Added `--set-default-layout` flag to save current layout as default on exit.
- *(2026-01-01)* **Architecture**: Introduced `TimelineDataProvider` protocol for decoupling `TimelineView`.
- *(2026-01-01)* **Architecture**: Added `DataHandler` signals for all data events.
- *(2026-01-02)* **Architecture**: Added `reload_markers_for_current_map` signal for auto-reloading markers.
- *(2026-01-02)* **Testing**: Added integration tests for signal wiring, timeline provider, and map/longform wiring.
- *(2026-01-04)* **Feature**: Implemented "Return to Present" button in Timeline and Entity Editor.
- *(2026-01-04)* **Feature**: Implemented text-based, card-style timeline rendering (`TimelineDisplayWidget`).
- *(2026-01-04)* **Feature**: Added collapsible LLM sections to Event/Entity editors.
- *(2026-01-03)* **Feature**: Implemented "Timeline Logic" for Temporal Relations (Staging and dynamic overrides).
- *(2026-01-03)* **UX**: Added collapsible timeline section to Entity Inspector.
- *(2026-01-04)* **Docs**: Added `docs/TEMPORAL_RELATIONS.md` guide.
- *(2026-01-04)* **Docs**: Established formal release policy and added status checking tools.

### Fixed
- *(2026-01-01)* **Stability**: Resolved startup crash caused by corrupted `QSettings`.
- *(2026-01-02)* **Stability**: Fixed startup crash caused by manager classes not inheriting from `QObject`.
- *(2026-01-02)* **Stability**: Fixed "QThread: Destroyed while thread is still running" warning on exit.
- *(2026-01-02)* **Bug**: Fixed map markers not appearing immediately after creation.
- *(2026-01-04)* **Quality**: Achieved 100% docstring coverage for timeline module.
- *(2026-01-04)* **Quality**: Resolved all ruff linting errors in timeline components.
- *(2026-01-04)* **Bug**: Fixed `check_docstrings.py` crash on single file arguments.
- *(2026-01-04)* **Testing**: Fixed integration test isolation issues (QTimer leak in MainWindow).

### Changed
- *(2026-01-02)* **Refactor**: Split `main.py` into `main_window.py` and `entry.py`.
- *(2026-01-02)* **Refactor**: Extracted `MapHandler` from MainWindow (~226 lines).
- *(2026-01-02)* **Refactor**: Extracted `TimelineGroupingManager` from MainWindow (~60 lines).
- *(2026-01-02)* **Refactor**: Extracted `AISearchManager` from MainWindow (~133 lines).
- *(2026-01-02)* **Refactor**: Extracted `LongformManager` and `WorkerManager` from MainWindow (~159 lines).
- *(2026-01-02)* **Refactor**: All manager classes now inherit from `QObject` for proper thread affinity.
- *(2026-01-01)* **Refactor**: `TimelineView` no longer accepts `DatabaseService` directly.
- *(2026-01-01)* **Refactor**: `TimelineWidget.set_db_service` removed.
- *(2026-01-01)* **Refactor**: UI components now receive data via `DataHandler` signals.
- *(2026-01-02)* **Cleanup**: Removed 20+ unused imports from `main_window.py`.

### Deprecated
- *(2026-01-01)* Direct access to `mainwindow.data_handler` from child widgets (use signals).
- *(2026-01-01)* Direct access to `mainwindow.timeline` from other widgets (use signals/ConnectionManager).

# Workspace and Layouts

## What this does

ProjektKraken offers activity workspaces: saved panel arrangements for different
tasks. Each uses the same four zones: Left, Center, Right, and Bottom. Panels can
move between zones as tabs.

Use this guide to arrange panels, save a workspace and find your entries. Begin
with an open world. Layout changes affect application preferences; they do not
reorganize the world's Events, Entities or chronology.

(help-workspace-navigation)=

## Main workspace

Choose an activity on the left: **Overview**, **Writing**, **Chronology**,
**Cartography**, **Connections**, or **Research**. Switching rearranges the
existing panels and remembers your changes to each arrangement. Your world,
selected Event or Entity, unsaved edits and viewing time stay unchanged.

Writing foregrounds the current Event or Entity inspector, with Longform as
another tab. Cartography foregrounds Map; Connections foregrounds Graph;
Research shows AI Search alongside the inspector. Timeline remains visible in
Overview, Chronology and Cartography by default. Opening a tool through
**View → Panels** changes only the current arrangement.

Navigation starts collapsed, with smaller, borderless activity icons and names
in tooltips. Use **Workspaces → Expand navigation** for labeled buttons, or
**Collapse navigation** to reclaim horizontal space. Your choice is remembered.
**Workspaces**, at the
bottom of the rail or in the menu bar, always lists destinations with full names.

- **Project** lists events, entities, and maps.
- **Event** edits the selected event.
- **Entity** edits the selected entity.
- **Timeline** shows dated events and the playhead.
- **Map** displays maps, markers, features, layers, and rasters.
- **Graph** visualizes relations.
- **Longform** arranges world content into a narrative outline.
- **AI Search** searches indexed world content.
- **History** shows available undo and redo operations.
- **Analysis** provides validation, temporal, and intelligence reports.

Use the checked entries under **View → Panels** to see which panels are open.
Check an entry to open its panel and activate its tab in its current zone;
uncheck it to close the panel. You can also close a panel with the close button
on its tab. Closing retains the panel's live content and editing state. Reopen it
from **View → Panels**. Activity buttons switch arrangements rather than opening
individual tools.

Drag tabs within a zone's tab bar to change their order. Drag a tab onto another
zone's tab bar to move it, placing it before or after the tab at the drop position.
You can also right-click a tab and choose **Move to Left**, **Move to Center**,
**Move to Right**, or
**Move to Bottom**. Moving a panel preserves its current editing state.
Empty or hidden zones temporarily open as **Drop panel here** targets while a
tab is being dragged. They collapse again if the drag is cancelled or ends
somewhere else.
If all Center panels are closed, the empty zone shows
**Open a panel from View → Panels**. Closing the last panel in another zone hides
that zone; reopening a panel reveals it again.

When a panel becomes narrow, its primary action remains visible and secondary
actions move into a **⋯** menu. Buttons keep their full labels instead of being
compressed. Widening the panel restores actions to the toolbar automatically.

Use **View → Zones** to hide or show Left, Right, or Bottom. Center always
remains available. Opening a panel in a hidden zone reopens that zone at its
previous useful size.

(help-workspace-keyboard)=

### Move between panels with the keyboard

Press **Tab** or **Shift+Tab** to move through controls in the current panel
region. Traversal wraps within its tab strip and active panel. Hidden panels,
closed sections and disabled controls are skipped. Focusing a workspace button
does not activate it; press **Enter** or **Space** to choose that workspace.

Press **F6** for the next visible region, or **Shift+F6** for the previous one.
The order is navigation rail, left, center, right, bottom, skipping hidden or
collapsed regions. Returning to a region restores its last available control;
otherwise focus starts at its tab strip or the active workspace button.
Use **View → Next panel region / Previous panel region** for the same actions.
Tab does not change a description; intentional indentation uses the
[writing menus](wiki-editor-markdown.md#indent-source-without-using-tab).

Dialogs, open menus and Help keep their own keyboard navigation. In an editable
table, Tab retains cell editing and navigation within the panel. In Focus writing,
Tab remains in the writing surface; F6 exits Focus writing and moves regions.

## Save a layout

1. Arrange the panels and resize the four zones.
2. Open **Workspaces → Save as workspace…**.
3. Enter a unique name and accept the dialog.
4. Choose another activity, then choose your custom entry under **Workspaces**
   to check the arrangement.

Each workspace remembers panel locations, tab order, active tabs, closed panels,
zone sizes and visibility automatically, including across restarts. Custom
workspaces appear in the Workspaces menu to keep the rail compact. Use
**Rename workspace…** or **Delete workspace…** for the active custom entry.
Built-in activities cannot be renamed or deleted. Deleting a custom workspace
requires confirmation and returns to Overview; world content is retained.

Use **Workspaces → Reset workspace layout** or **View → Reset workspace layout**
and confirm to restore only the active arrangement. Built-ins return to their
factory layout; custom entries return to the arrangement captured when created.
Cancel leaves the arrangement unchanged. The outer window does not move or resize.

Existing named layouts become custom workspaces on upgrade, and the previous
session's arrangement becomes Overview. Workspaces are saved on this computer;
they do not travel with exported worlds. Switching away from Focus writing exits
that temporary presentation while retaining the draft and caret.

## Capture screenshots and recordings

Capture Mode gives the window an exact size for screenshots and recordings, so
you can take the same shot again. It works on Windows. Kraken does not record;
use Snipping Tool or another capture tool and select the window contents below
the title bar.

1. Choose **View → Capture Mode** and a size.
2. Arrange the panels. Choose **View → Capture Mode → Save layout to preset** to
   keep the arrangement for that size.
3. Capture the window with your capture tool.
4. Press **Ctrl+Shift+F11** or choose **View → Capture Mode → Exit Capture Mode**.

| Preset | Size in screen pixels |
| --- | --- |
| YouTube video, Bluesky landscape 16:9 | 1920 × 1080 |
| Stories, Reels, TikTok, Shorts, Bluesky video 9:16 | 720 × 1280 |
| Instagram, Bluesky square post 1:1 | 1080 × 1080 |
| Instagram, Facebook, Bluesky portrait post 4:5 | 1080 × 1350 |
| X landscape post 16:9 | 1600 × 900 |
| YouTube thumbnail, X video 16:9 | 1280 × 720 |
| Facebook, LinkedIn, Bluesky link preview 1.91:1 | 1200 × 630 |

The names show common uses. Platforms change their recommendations, so check
theirs if a size matters. Stories, Reels, TikTok and Shorts are usually uploaded
at 1080 × 1920: enlarge the 720 × 1280 capture afterwards, which makes text a
little softer.

Choose **Custom size…** to save another size under your own name. Presets
narrower than 1600 pixels, and portrait and square ones, start with the side
panels hidden. To return a preset to its default arrangement, choose **Reset
preset layout**.

The status bar shows only Scope, the World date and the Playhead date, in smaller
text. Status messages and the AI access indicator are hidden, although AI access
stays on if it was on. Very long calendar dates can be cut off in narrow sizes.

The title bar shows the current size. If the size does not fit on your screen,
or the layout needs more room, Kraken says so and stays in the normal window.
Leaving Capture Mode or closing Kraken restores your window and workspace.
Workspaces cannot be switched, saved or reset during capture. Presets are saved
on this computer and do not travel with worlds.

## Change the theme

1. Open **Settings** and choose **Appearance**.
2. Under **Kraken**, choose the default theme. Under **This World**, choose an
   override or **Use Kraken default**.
3. Choose **Apply** to use the saved choice.

(help-settings-center)=

## Configure Kraken and the current world

Choose **Settings** in the main menu bar. It opens Settings Center directly,
without a dropdown. The window stays open while you work. All configuration
pages are reached here; other panels do not contain settings launchers.

Choose **Kraken** for local preferences or **This World — ‹name›** for portable
world configuration. Search finds settings in both scopes and shows each
result's scope. Pending edits survive page, scope and search changes.

| Category | Kraken | This World |
| --- | --- | --- |
| Appearance | Default theme | World theme override |
| Writing | Description font, Longform refresh, spelling, language and LanguageTool account | Auto-create relations from WikiLinks |
| Timeline | Snap to Events | Calendar, grouping order and tag colours |
| Analysis | Editorial checks | — |
| AI | Providers, models, connections, automatic indexing and summary settings | Creative preferences, prompts, templates and index exclusions |
| Graph | — | Visual lexicon: node and relation styles |
| Relation Dictionary | — | Connection wording and guidance for this world |
| Backups & storage | Backup interval, retention and locations | — |
| Advanced | Targeted preference and workspace resets | — |

**Apply** saves pending edits and keeps the window open. **OK** saves and closes.
**Cancel** discards changes since the last successful Apply. Closing with pending
changes offers **Apply / Discard / Keep editing**. World changes appear as one
undoable history action; local preferences and credentials are saved separately.
If a backend fails, the failed edits remain pending and the message explains the
failure. Successfully saved groups are not undone by a later Cancel.
The Relation Dictionary saves definitions through its own review.

**Pending** identifies unsaved edits; **Customized** identifies saved non-default
values. Inline controls such as Snap to Events apply immediately. If another
control changes a setting you are editing, choose **Use current value** or
**Keep my edit** before applying. Selecting another world protects pending world
changes while retaining independent Kraken drafts. World selection currently
requires an application restart.

### Reset selected preferences

Search for a preference to use **Reset selected setting**, or choose **Reset page**.
These actions stage eligible defaults until Apply. **Advanced → Reset Kraken
preferences** also stages local defaults, without resetting world configuration.
Calendar contents, authored tag colours and task-template resources are excluded
from generic resets. World theme reset restores inheritance from Kraken.

**Reset workspace state…** requires confirmation and Apply, then takes effect on
the next startup. It resets built-in activity layouts, rail display, transient
window/view state and filters. Custom workspaces are retained. Worlds,
registered world locations and trust, credentials, named layouts, brush presets
and recent colour history remain intact. The launcher option `--reset-settings`
uses the same local preference boundary and does not clear those resources.

### Connections, portability and index changes

Provider connections, local model paths and credentials remain on this computer.
LanguageTool credentials use the OS credential store. A failed credential
migration retains the previous value rather than silently losing access.

WikiLink auto-relations and semantic-index exclusions are world policies. Existing
worlds import their legacy local values once; newly created worlds begin with
auto-relations off and no additional excluded attributes. Moving a world retains
its saved policy. Changing exclusions does not remove already indexed material:
apply the setting, then explicitly rebuild the complete index. Index rebuilding
and backup creation/restoration are operations, not effects of Apply.

(help-inspect-relation-dictionary-open)=

### Customize how connections read in this world

Use the Relation Dictionary to give a relation type a forward label and a
reverse label. A relation type has a stable key, such as `member_of`. All
connections with that exact key in the current world use the saved wording.

1. Open **Settings → This World → Relation Dictionary** to see the definitions.
2. Select a saved definition, a used key, or a suggestion from **Kraken defaults**,
   then choose **Open definition**. Choose **Add definition** to enter a new key.
3. Enter the labels and description. Expand **Advanced** if you want to write
   complete sentences for either end of the connection.
4. Choose **Review impact**. Check the number of saved connections that use
   this key and compare the before and after wording.
5. Choose **Save definition**, then open a connection that uses the key to
   see the new wording. The save creates one Undo action.

Use **Back to definitions** to return to the list. You can visit other Settings
pages and return to the same draft. **Save definition** saves the reviewed
definition independently of **Apply**, which saves Settings preferences.

Saved definitions travel with the world in full-world packages and backups.

#### Membership and event participation

Use **Member of** (`member_of`) for membership between Entities. For example,
a character can be a member of a guild. Use **Involves** (`involved`) or
**Participated in** (`participated_in`) for an Event and its participants.

When a **Member of** connection starts at an Event, World Context shows it as
a direct connection and the Event editor lists it under **Other connections**.
Kraken protects the `member_of` key from migration.

(help-inspect-relation-dictionary-list)=

**Relation definitions** — Choose from definitions saved in this world, types
already used by its connections, and suggestions from Kraken defaults.
Saving a suggestion gives this world its own copy.

(help-inspect-relation-dictionary-wording)=

**Definition fields** — The stable key becomes read-only after saving. The
forward label reads from the saved source and the reverse label reads from the
saved target. In **Advanced**, templates can use `{source}` and `{target}` in
either sentence. Both placeholders refer to the original ends of the saved
connection. If you leave a sentence blank, Kraken uses the applicable label.

(help-inspect-relation-dictionary-endpoints)=

**Preferred source and target** — Choose Entity, Event, or Any kind for each
end. These preferences affect suggestions and advisory messages during relation
authoring. Authors can still save connections between other kinds of entries.

(help-inspect-relation-dictionary-flags)=

**Definition enabled** and **Symmetric meaning** — Disable a definition to
restore wording based on the saved key. Enable it to use the definition again.
Symmetry records that the meaning applies in either direction. Each connection
keeps its original direction and identity.

(help-inspect-relation-dictionary-review)=

**Review impact** — Compare the current and proposed wording, preferred
endpoint kinds, and symmetry. The count covers saved connections across the
world, including connections outside the current view.

(help-inspect-relation-dictionary-save)=

**Save definition** — Save the reviewed change to the named world as one Undo
action. If the dictionary or reviewed usage changes before the save completes,
return to the definition and review the current impact before saving.

(help-inspect-relation-removal)=

#### Remove a saved relation definition

Open the definition and choose **Advanced → Remove definition…**. Review the
number of connections that use the key and the fallback wording, then choose
**Remove definition**. The connections still use their saved key. Undo restores
the definition. Use **Definition enabled** to keep a definition for later.

(help-inspect-relation-migration)=

#### Change a custom relation key across a world

1. In the Relation Dictionary, open the custom key and choose
   **Advanced → Migrate identifier…**.
2. Enter an unused key and choose **Review migration**. Check the exact mapping,
   the number of stored connections and the settings Kraken will update.
3. Choose **Back up and migrate**. Kraken verifies the checkpoint before updating
   the world. Open an affected connection to check its new key.

Connections keep their original IDs, endpoints, direction, dates and notes.
The confirmation starts fresh Undo and Redo stacks. To reverse the change, use
**Restore from backup** with the checkpoint path shown after migration. Restoring
the checkpoint also rolls back later changes. Keys used by built-in behavior
are protected.

(help-inspect-relation-preset-export)=

#### Reuse relation definitions in another world

1. In the source world's **Relation Dictionary**, choose **Export preset…**.
   Use **Skip** for any definitions you want to leave out, then choose
   **Save preset…** and name the JSON file.
2. Open the destination world's **Relation Dictionary**. Choose **Import preset…**
   and open that file.
3. Select each key to review its wording and the number of connections that use it
   in this world. For a conflict, choose **Keep existing** or **Replace**. Use
   **Skip** to leave out an addition.
4. Choose **Import definitions**. Open an imported definition to verify its
   wording. Undo restores the dictionary from before the import in one step.

The destination stores its own copies. Later edits apply to that world. The
source definitions and preset file retain their saved wording.

(help-inspect-relation-preset-import)=

**Import preset…** — Open a Kraken relation preset for review. If the destination
changes during review, check the refreshed preview and choose again.

(help-inspect-relation-preset-review)=

**Preset review** — Select a key to compare its current and proposed wording and
see its usage count. A conflict requires a choice. An unavailable key includes
a reason. **Import definitions** saves the selected changes together.

(help-inspect-settings-center-search)=

**Search all settings** — Find configuration by its name, category or aliases in
both Kraken and This World. Search never examines credential values.

(help-inspect-settings-center-open)=

**Settings** — Open or raise the single configuration window directly from the
main menu bar. Reopening preserves pending changes.

(help-inspect-settings-center-scope)=

**Scope** — Kraken settings stay local. This World settings travel with the named
world. Switching scope preserves unapplied edits.

(help-inspect-settings-center-navigation)=

**Categories and results** — Select a category or search result to reveal its
controls. Pending and Customized identify different saved states.

(help-inspect-settings-center-preference)=

**Preference** — Edit the named setting in the displayed scope. Apply saves;
Cancel discards unapplied changes. Reset is available only for eligible defaults.

(help-inspect-settings-center-apply)=

**Apply** — Validate and save pending edits across pages. The window remains open;
failed groups remain pending with an explanation.

(help-inspect-settings-center-ok)=

**OK** — Apply pending edits and close after successful persistence.

(help-inspect-settings-center-cancel)=

**Cancel** — Discard changes since the last successful Apply and close. Already
acknowledged changes remain saved.

(help-inspect-settings-center-exclusions)=

**Index exclusions** — Enter comma-separated attribute names excluded from this
world's semantic index. Apply saves the policy; explicitly rebuild the full index
to replace existing indexed material. Attributes beginning with `_` are already
excluded by the indexing rules.

(help-explorer-browsing)=

## Find and organize Explorer entries

1. Open **Project** from **View → Panels** if the Explorer is closed.
2. Enter part of an existing entry's name in its search field.
3. Review the filters if the expected entry is missing, then select the result.
4. Clear the search and filters to show the full list again.

The selected entry opens through the normal draft safeguards. Sorting changes
display order, not saved dates or content; filtering never deletes entries.
Event rows show the name first, followed by the date.

Creating or opening an entry keeps your search, tag and category filters. If
those filters hide the entry you are editing, it appears once at the top of
Explorer with **Active item · Hidden by filters** beneath its name. You can
check, drag or use the row's actions as usual. It scrolls with the list.

Saving, autosaving or refreshing keeps that entry active. The extra caption
disappears when the entry matches the filters again; opening another entry
replaces the active row. Clear the search and filters when you want to return
to the full list.

(help-explorer-batch-edit)=

## Edit tags or an attribute on several entries

Check the boxes beside the Entities and Events you want to change. Checked
entries are separate from the entry you have open; entries hidden by a filter
remain checked. Save or discard unfinished work in affected editors and wait
for pending saves before continuing.

1. Choose **Batch Edit…** in the Explorer toolbar or its **More actions** menu.
2. Choose one operation: **Add tags**, **Remove tags**, **Set attribute**,
   **Set attribute only if missing**, or **Remove attribute**.
3. Enter the tag names, or the custom attribute name and its typed value.
4. Choose **Preview**. Review the numbers of changed and unchanged objects.
   Existing values overwritten are included in the changed count.
5. Choose **Apply**. The whole batch becomes one Undo entry. The boxes remain
   checked so you can perform another operation on the same entries.

**Set attribute only if missing** leaves an existing value alone, including an
explicit null value. A String, Number and Boolean retain their respective types.
Core fields and names beginning with an underscore cannot be edited here.
Entity attributes change saved baseline values; dated overrides continue to take
precedence when viewing history. Event dates and relationships are not edited.

Changing an input requires another Preview. Apply is unavailable when nothing
would change. If a checked entry was deleted, or affected metadata changed after
the preview, the whole batch is rejected. Review the message and preview again;
close the dialog and adjust the checked entries if necessary. Failed batches do
not partially apply. **Cancel** leaves the world unchanged; once Apply is
submitted, wait for its result and use Undo to reverse a successful batch.

(help-batch-metadata-operation)=

**Operation** — Choose one tag or custom attribute operation for all checked
objects. Preview reports objects rather than individual tags or attribute values.

(help-batch-metadata-key)=

**Attribute** — Enter a custom attribute name. Blank names, internal names
beginning with an underscore and core fields such as name or date are rejected.

(help-batch-metadata-type)=

**Type** — Choose String, Number or Boolean for the value being set. Changing
the type invalidates the preview. Remove attribute does not need a type or value.

(help-batch-metadata-value)=

**Value** — Enter the exact String or a finite Number to set. Empty strings are
allowed. Invalid numbers block preview rather than being converted to zero.

(help-batch-metadata-boolean)=

**True** — Checked sets Boolean true; unchecked sets Boolean false. This is a
typed value, distinct from a number or the words “true” and “false”.

(help-batch-metadata-preview)=

**Preview** — Read saved metadata and count changed, unchanged and overwritten
objects. Overwritten counts existing, different values replaced by Set attribute.
No data is changed. An unchanged batch cannot be applied.

(help-batch-metadata-apply)=

**Apply** — Verify the preview against saved metadata, then apply the entire
batch as one undoable operation. Any conflict or failure rejects the whole batch.
Wait for acknowledgement; checked selection is retained after success.

(help-batch-metadata-cancel)=

**Cancel** — Close the dialog without applying its operation, retaining checked
entries and editor drafts. Cancellation is available during preview but must
wait for acknowledgement after Apply has been submitted.

(help-history-undo)=

## Review undo and redo history

Undo reverses a supported content change; Redo reapplies it. The History panel lists the
available operations. Clearing history removes these recovery steps without undoing
their effects. World restore and interface layout changes are not ordinary undoable
content edits.

(help-configure-authoring-scope)=

## Focus on an adventure

1. Add an adventure tag to the Entities and Events you want to work with.
2. Open **View → Authoring Scope** and select the tags that define the scope.
   Choose **ANY** to show entries with at least one selected tag, or **ALL**
   to require every selected tag.
3. For an ANY scope with several tags, choose which of those tags new entries
   receive when Context Tags follow the scope. Select **Apply Scope**.
4. Check Explorer, Timeline, Graph, or Search. Their existing filters still apply.
   An active entry can stay open with an outside-scope notice.

Use **View → Context Tags Follow Scope** to use the scope's creation defaults.
**Set Custom Context Tags** gives you an independent set of creation tags.
Choose **Show All Content** in Authoring Scope to return to the whole world.

## Interface control reference

(help-inspect-authoring-scope)=

**Authoring Scope** narrows Explorer, Timeline, Graph, and Search to a tag
expression saved for this world. Historical calculations use the full chronology.

(help-inspect-scope-visible-tags)=

**Visible tags** selects the tags that an entry must match to appear in the
scoped views. The Match setting determines whether any or all are required.

(help-inspect-scope-creation-tags)=

**Creation tags** chooses which selected tags Follow Scope adds to new entries
under a multi-tag ANY scope.

These explanations describe the software operation. Inspecting a control does not run it or read your entered values.



(help-inspect-src-gui-dialogs-about-dialog-aboutdialog-init-close-btn)=

**Close** — Close the application information dialog.

(help-inspect-src-gui-dialogs-filter-dialog-filterdialog-init-self-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-keyboard-shortcuts-dialog-keyboardshortcutsdialog-init-close-btn)=

**Close shortcuts** — Close the keyboard-shortcut reference.

(help-inspect-src-gui-dialogs-raster-query-dialog-conditionrow-init-self-layer-combo)=

**Query layer** — Choose the raster layer tested by this spatial-query condition.

(help-inspect-src-gui-dialogs-raster-query-dialog-conditionrow-init-self-op-combo)=

**Comparison** — Choose how raster values are compared for this condition, such as
equality or a range.

(help-inspect-src-gui-dialogs-raster-query-dialog-conditionrow-init-self-value-spin)=

**Comparison value** — Set the value tested by this spatial-query condition, using the
selected layer's value scale.

(help-inspect-src-gui-dialogs-raster-query-dialog-conditionrow-init-self-max-spin)=

**Range maximum** — Set the upper value for a range condition. Other comparison types do
not require this bound.

(help-inspect-src-gui-widgets-empty-state-widget-emptystatewidget-add-action-button)=

**Start this task** — Start the task offered by this empty view. The linked task
describes its creation or recovery steps.

(help-inspect-src-gui-widgets-entity-list-entitylistwidget-init-self-btn-refresh)=

**Refresh** — Reload the current EntityList view from its available data. Refresh does
not mean undo or backup restoration.

(help-inspect-src-gui-widgets-entity-list-entitylistwidget-init-self-list-widget)=

**Entity list** — Browse Entities in the current world and choose one to inspect.

(help-inspect-src-gui-widgets-event-list-eventlistwidget-init-self-btn-refresh)=

**Refresh List** — Reload the current EventList view from its available data. Refresh
does not mean undo or backup restoration.

(help-inspect-src-gui-widgets-event-list-eventlistwidget-init-self-list-widget)=

**Event list** — Browse Events in the current world and choose one to inspect.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-list-include)=

**Included filters** — Choose the tags or types that matching entries must satisfy. Any
and All control how these choices combine.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-radio-include-any)=

**Match any included filter** — Include entries matching at least one selected include
criterion.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-radio-include-all)=

**Match all included filters** — Include only entries matching every selected include
criterion.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-list-exclude)=

**Excluded filters** — Choose tags or types to exclude from this view. The adjacent Any
or All choice controls how exclusion criteria combine.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-radio-exclude-any)=

**Exclude any match** — Exclude entries that match at least one selected exclusion
criterion.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-radio-exclude-all)=

**Exclude all matches** — Exclude entries only when they match every selected exclusion
criterion.

(help-inspect-src-gui-widgets-filter-widget-filterwidget-setup-ui-self-check-case)=

**Case-sensitive filters** — Distinguish uppercase and lowercase when matching these
filter criteria.

(help-inspect-src-gui-widgets-history-panel-historypanelwidget-setup-ui-self-undo-btn)=

**⟲ Undo** — Reverse the most recent available content operation. This does not restore
a world backup or reset the workspace layout.

(help-inspect-src-gui-widgets-history-panel-historypanelwidget-setup-ui-self-redo-btn)=

**⟳ Redo** — Reapply the next available operation that was undone. A new content change
can replace the redo branch.

(help-inspect-src-gui-widgets-history-panel-historypanelwidget-setup-ui-self-clear-btn)=

**✕ Clear** — Clear the available undo/redo history. Existing world changes remain in
place, but these history steps can no longer be used to reverse them.

(help-inspect-src-gui-widgets-history-panel-historypanelwidget-setup-ui-self-command-list)=

**Undo history** — Review recorded content operations and their undo or redo status. Use
the Undo or Redo buttons to change content.

(help-inspect-src-gui-widgets-inspector-section-auxiliarysectionhome-init-show)=

**Show** — Reveal the indicated panel, section or information without creating a new
world entry.

(help-inspect-src-gui-widgets-inspector-section-auxiliarysectionhome-init-restore)=

**Return section here** — Move this inspector section back to its original tab location
while retaining its live editing state.

(help-inspect-src-gui-widgets-inspector-section-auxiliarysectionhome-init-return-button)=

**Return section here** — Move this inspector section back to its original tab location
while retaining its live editing state.

(help-inspect-src-gui-widgets-overflow-toolbar-overflowtoolbar-init-self-overflow-menu)=

**Overflow menu** — Open the Overflow menu menu to choose a related operation. Opening
the menu does not apply any of its actions.

(help-inspect-src-gui-widgets-overflow-toolbar-overflowtoolbar-add-button-action)=

**Overflow action** — Use the same operation as the corresponding toolbar control.
Inspection retains that control's own task explanation.

(help-inspect-src-gui-widgets-splitter-tab-inspector-draggabletabwidget-init-self-overflow-button)=

**Overflow button** — Open the Overflow button menu to choose a related operation.
Opening the menu does not apply any of its actions.

(help-inspect-src-gui-widgets-splitter-tab-inspector-draggabletabwidget-init-self-overflow-menu)=

**Overflow menu** — Open the Overflow menu menu to choose a related operation. Opening
the menu does not apply any of its actions.

(help-inspect-src-gui-widgets-splitter-tab-inspector-draggabletabwidget-show-layout-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-splitter-tab-inspector-draggabletabwidget-show-layout-menu-split)=

**Split active section below** — Place the active inspector section in a separate split
below. The underlying entry and description remain the same.

(help-inspect-src-gui-widgets-splitter-tab-inspector-splittertabinspector-populate-sections-split)=

**Split active section below** — Place the active inspector section in a separate split
below. The underlying entry and description remain the same.

(help-inspect-src-gui-widgets-splitter-tab-inspector-splittertabinspector-populate-sections-action)=

**Inspector section placement** — Show or move the indicated inspector section. Its live
editor and underlying entry are retained.

(help-inspect-src-gui-widgets-splitter-tab-inspector-splittertabinspector-populate-sections-restore)=

**Restore section** — Return this inspector section from its split to the ordinary tab
layout. This does not restore a world backup.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-refresh)=

**Refresh** — Reload the Explorer list from the current world. Refresh does not delete
entries or change their content.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-search-bar)=

**Search bar** — Filter Explorer entries by the text you enter. This narrows the visible
results without editing the entries. An active entry outside those results stays
at the top with **Active item · Hidden by filters**.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-filter-combo)=

**Filter combo** — Choose which entry category appears in the results. An active
entry excluded by this filter stays at the top with **Active item · Hidden by filters**.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-filter)=

**Filter...** — Open advanced filtering options (tags, subtypes).

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-clear-filters)=

**Clear Filters** — Clear the advanced tag filters. Use the search field's clear
button to remove its text, and choose **All Items** to remove the category filter.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-sort-combo)=

**Sort combo** — Choose whether Explorer results are ordered by name, creation time,
lore date or type. An active entry hidden by filters stays first. Sorting does not
alter event dates.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-sort-dir)=

**Sort dir** — Switch between Ascending and Descending order.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-hashed-colors)=

**Color items by type** — Use theme-aware category colors in Project Explorer.
Entity rows retain their written type beside the name, including when long
names are shortened. The full name and type remain in the tooltip and accessible
text. The world has 24 theme-aware palette entries. Its saved Entity and Event
types receive unused entries automatically, without predefined type names.
Adding a type preserves previous assignments. Filtering, sorting, reopening and
portable world copies retain the saved assignments; changing themes changes the
palette's appearance while retaining each type's slot. Removed types retain their
assignments so undo or re-adding the same type restores its color. After all 24
entries are allocated, later types share the least-used entries; use the written
type to distinguish them. Until settings are loaded, rows use ordinary identity
colors. Turning this off restores Entity/Event
identity colors. This view option does not change Graph Visual Lexicon styles,
authored colors or Timeline date meaning.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-export-action)=

**Export to Obsidian (.md)...** — Choose the destination and options for exporting the
selected content. Export produces a separate output; it does not delete the source
entries.

(help-inspect-src-gui-workspace-pane-container-panecontainer-show-tab-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-workspace-pane-container-panecontainer-show-tab-menu-action)=

**Move panel** — Move the panel to the indicated workspace destination while retaining
its current editing state.

(help-inspect-src-app-ui-manager-uimanager-create-file-menu-file-menu)=

**File** — Open the File menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-app-ui-manager-uimanager-create-file-menu-icon-library-action)=

**Icon Library...** — Import and manage project icons without selecting a marker.

(help-inspect-src-app-ui-manager-uimanager-create-file-menu-exit-action)=

**Exit** — Close the application through its normal unfinished-work safeguards.
Inspecting this action does not close the session.

(help-inspect-src-app-ui-manager-uimanager-create-edit-menu-edit-menu)=

**Edit** — Open the Edit menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-app-ui-manager-uimanager-create-edit-menu-self-undo-action)=

**Undo** — Reverse the most recent available content operation. This does not restore a
world backup or reset the workspace layout.

(help-inspect-src-app-ui-manager-uimanager-create-edit-menu-self-redo-action)=

**Redo** — Reapply the next available operation that was undone. A new content change
can replace the redo branch.

(help-inspect-src-app-ui-manager-uimanager-create-view-menu-view-menu)=

**View** — Open the View menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-app-ui-manager-uimanager-create-view-menu-panels-menu)=

**Panels** — Open the Panels menu to choose a related operation. Opening the menu does
not apply any of its actions.

(help-inspect-src-app-ui-manager-uimanager-create-view-menu-zones-menu)=

**Zones** — Open the Zones menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-app-ui-manager-uimanager-create-view-menu-theme-menu)=

**Appearance** — Configure theme defaults and overrides under **Settings →
This World → Appearance**. The former View launcher is removed.

(help-inspect-src-app-ui-manager-uimanager-create-view-menu-reset-action)=

**Reset workspace layout** — Confirm before restoring only the active workspace's
default arrangement. Custom workspaces return to their creation arrangement.
Other workspaces and world content are retained.

(help-inspect-capture-mode)=

**Capture Mode** — Give the window an exact size for screenshots and recordings,
save a layout for that size, or return to the normal window with
**Ctrl+Shift+F11**. World content and your normal workspaces are retained.

(help-inspect-src-app-ui-manager-uimanager-create-layouts-menu-self-layouts-menu)=

**Workspaces** — Choose a saved activity arrangement or manage custom workspaces.
Opening this menu does not switch activities or save world content.

(help-inspect-src-app-ui-manager-uimanager-refresh-layouts-menu-save-action)=

**Save current layout** — Name and save the current workspace arrangement for later
reuse through **Workspaces → Save as workspace…**. This does not save or back up world content.

(help-inspect-src-app-ui-manager-uimanager-refresh-layouts-menu-no-layouts)=

**No saved layouts** — The former Layouts menu has been replaced by Workspaces.
Use **Save as workspace…** to create a named arrangement.

(help-inspect-src-app-ui-manager-uimanager-refresh-layouts-menu-restore-action)=

**Restore layout** — Existing saved layouts are now custom entries under Workspaces.
Choosing one applies its saved arrangement. World content is unchanged.

(help-inspect-src-app-ui-manager-uimanager-refresh-layouts-menu-delete-action)=

**Delete saved layout** — Remove this named workspace layout. The current world's
content and backups are retained. Use **Workspaces → Delete workspace…** for the
active custom entry.

(help-inspect-src-app-ui-manager-uimanager-refresh-layouts-menu-reset-action)=

**Reset workspace layout** — Confirm a reset of only the active arrangement through
Workspaces. Custom workspaces return to their creation arrangement; other
workspaces and world content are retained.

(help-inspect-src-app-ui-manager-uimanager-create-timeline-menu-timeline-menu)=

**Timeline** — Open the Timeline menu to choose a related operation. Opening the menu
does not apply any of its actions.

(help-inspect-src-app-ui-manager-uimanager-create-timeline-menu-self-grouping-config-action)=

**Grouping** — Choose tags, their order and multi-tag behavior under
**Settings → This World → Timeline**. Choose Apply to save.

(help-inspect-src-app-ui-manager-uimanager-create-timeline-menu-self-grouping-clear-action)=

**Clear grouping** — Remove the Timeline grouping configuration without deleting tags or
Events.

(help-inspect-src-app-ui-manager-uimanager-create-timeline-menu-calendar-action)=

**Calendar** — Configure lore date formatting under **Settings → This World
→ Timeline**. Review calendar changes carefully before Apply.

(help-inspect-src-app-ui-manager-uimanager-create-settings-menu-settings-menu)=

**Settings** — Open or raise Settings Center directly from the main menu bar.
There is no Settings dropdown. Opening the window does not apply pending edits.

(help-inspect-src-app-ui-manager-uimanager-create-settings-menu-self-auto-relation-action)=

**Auto-Create Relations from Wikilinks** — When enabled, saving a wiki link creates a
mentions relation to its target in this world. The policy travels with the world.

(help-inspect-src-app-ui-manager-uimanager-create-settings-menu-self-longform-refresh-action)=

**Automatic Longform refresh** — Choose whether Longform automatically refreshes when
world content changes. This is separate from document membership and world backup
recovery.

(help-inspect-src-gui-dialogs-grouping-config-dialog-taglistitem-init-self-checkbox)=

**Include grouping tag** — Include this tag as a Timeline group. Its position in the
list determines priority in First Match mode.


(help-inspect-workspace-focus-region)=

**Next / previous panel region** — Move keyboard focus between visible regions
without activating another workspace or opening an inactive panel. The previous
control is restored where available. F6 moves forward; Shift+F6 moves backward.

(help-inspect-workspace-show-panel)=

**Panel visibility** — Check to open and activate the indicated workspace panel;
uncheck to close it. Its existing content and editing state are retained.

(help-inspect-workspace-close-panel)=

**Close panel** — Close this panel's tab while retaining its live content and
editing state. Reopen it from **View → Panels** in its current workspace zone.
When tabs overflow, scroll the tab into view to reach its close button, or
uncheck the panel under **View → Panels**. Scrolled-out close buttons do not
receive keyboard focus. Closing a panel does not delete world content.

(help-inspect-workspace-show-zone)=

**Workspace zone** — Show or hide the indicated group of workspace panels. Hidden panels and world content are retained.

(help-inspect-workspace-theme)=

**Interface theme** — Configure the Kraken default and the world's optional override
in the Settings Center. Applying a theme preserves the authoring origin.

(help-inspect-workspace-saved-layout)=

**Saved workspace layout** — Existing named layouts appear as custom destinations
under Workspaces. Choose one to activate it; Delete workspace removes only the
active custom entry after confirmation. World content is retained.

(help-inspect-workspace-activity)=

**Activity workspace** — Switch to a saved arrangement of existing panels. The
checked activity identifies the current workspace. Clicking it again leaves the
layout unchanged. Switching retains the selected object, unsaved edits and viewing
time. Workspaces opens the full-name destination and management menu; Collapse
navigation or Expand navigation changes only the rail display.

(help-inspect-workspace-manage)=

**Manage workspaces** — Choose a destination by name, or save the current layout
as a custom workspace. Rename and Delete apply only to custom entries. Delete
requires confirmation and returns to Overview. Reset requires confirmation and
restores only the active workspace: its factory layout for a built-in activity,
or its creation layout for a custom entry. Collapse/Expand navigation changes the
rail display. These local arrangements do not save, delete or export world content.

# Maps, Layers, and Rasters

## What this does

Maps combine an image with placed events and entities, drawn paths and regions,
temporal trajectories, nested detail maps, and optional editable raster layers.

Start with an open world and an image for a new map, or an existing map for
editing. Use this guide to choose the operation that matches your intended
change. [Time and historical state](temporal-model.md#shape-location-and-presence)
explains why a border, a journey and existence dates are separate assertions.

## Create and open a map

1. Open the Explorer's **New** menu.
2. Select **Create Map**.
3. Choose an image and provide a name.
4. Select the map in Project or the Map panel.

Check that the image appears before placing features. Creating a map does not
place your existing Events or Entities on it. Cancel the creation dialog if
the wrong image was selected; avoid creating a second map to repair a missing
asset without first checking the world's asset files.

(help-map-settings)=

## Configure the selected map

Open **Map settings** in the map toolbar to configure the map currently selected
in the map selector. At narrow widths, open the toolbar overflow and choose
**Map settings** there. The menu groups its controls by purpose:

| Section | Controls |
| --- | --- |
| Scale | Scale and distance calibration… |
| Map hierarchy | Manage Map Hierarchy…; Make independent; Attach or change parent… |
| Detail-map footprints | Show Footprints; Edit Footprint… |
| Separate deletion action | Delete map… |

Choose **Scale and distance calibration…** to enter a known map width or begin
measurement-based calibration. Accept the scale dialog to save its proposed
width, or cancel to leave it unchanged. Any independent map can contain detail
maps; no master designation is required. Show footprints before editing an
existing placement. **Delete map…**
still asks for confirmation before deletion.

Opening or dismissing Map settings does not apply a change. Feature settings
remain in **Feature actions**, and collection settings remain in **Group actions**
in Layers. **Fit to View** remains a separate toolbar control for navigation.
For attachment and reorganization, see [Independent and detail maps](#master-and-detail-maps).

(help-map-features)=

## Add markers and features

Use markers to place entries on a map, paths to draw routes or lines, and regions to
draw areas.

1. Open a map.
2. Choose **Add Marker**, **Draw Path**, or **Draw Region**.
3. Place the marker preview or draw the vertices.
4. Choose **Confirm** or press **Enter** to finish. Choose **Cancel** or press **Escape** to discard the draft.

Check the saved feature on the map and in Layers. A preview alone is not a
saved marker, path or region. Use Undo for an accepted supported feature change.

Before confirming a marker, click elsewhere to move its preview. Paths require at least
two vertices; regions require at least three.

Click an existing feature to select it on the map. Choose **Open in inspector** when you
deliberately want to open its linked Event or Entity. Selection can update an inspector
already visible in another workspace zone, subject to draft safeguards; it does not
automatically replace a hidden inspector or one sharing the map’s zone.

Use **Feature actions** for appearance changes, historical geometry and other feature
operations. The actions are also available through Layers and the toolbar overflow at
narrow widths.

After selecting a row in Layers, move the pointer back onto the map and hold
**Space** while dragging to pan. This preserves the selected row and its
visibility. While working inside the Layers tree, **Space** still toggles the
focused row's visibility. Returning the pointer to the map does not interrupt
text entry or an unfinished Layers drag.

**Example:** Place Ada’s court as a marker and draw the kingdom as a region. Use a
trajectory for movement over time, historical geometry for changing borders, and
existence dates for when a feature is present.

**Related:** {ref}`Historical geometry <help-map-historical-geometry>` · {ref}`Feature
visibility <help-map-visibility>` · {ref}`Map trajectories <help-map-trajectories>`

(help-map-appearance)=

### Feature appearance and sizing

**Icon size while zooming** changes the selected marker's footprint or screen
size. **Visible at zoom levels**, in Feature properties, controls when it is
shown. These are independent settings; containing groups can further restrict
visibility.

Select a point marker and choose **Feature actions > Change icon…** to use a bundled icon,
reuse an icon stored in the world, or import an SVG, PNG, JPG/JPEG, or WebP
file. Imported icons are copied into the portable world's `assets/images/`
folder. SVG markers support fill and border styling. Raster icons retain their
original colours and transparency; their vector-only styling actions are
disabled, but their size controls remain available.

Point-marker icons scale with the map by default. This gives character tokens
and location symbols a stable footprint: zooming in makes both the map and its
icons larger. Choose **Feature actions > Advanced appearance > Icon size while zooming…** to set that marker's behavior and size. Uncalibrated maps use a
percentage of total map width; calibrated maps also offer metres and
kilometres as alternate representations of the same map-space footprint.

Choose **Fixed on screen** for an individual overview symbol that should remain
readable at every zoom level. Different markers on the same map may use
different modes and sizes. Labels stay screen-sized and collision-managed, but
remain visually attached to their marker instead of drifting away from it.

Use **Feature actions > Advanced appearance > Copy appearance** and **Paste appearance** to transfer a
marker's icon, colours, border, sizing, and icon anchor without copying its
position, layer, timeline validity, or linked object. Choose **Feature actions >
Edit appearance** for direct manipulation: drag the corner handle to resize the
marker and move the anchor handle to select the point in the artwork that
should remain attached to the map coordinate. The edit banner shows the active
size and anchor percentages. Choose **Confirm** or press **Enter** to save the
edit as one undoable change; **Cancel** or **Escape** restores the previous
appearance. Use
**Reset Anchor to Centre** to return to the legacy centred attachment.

Snapping helps align new or edited vertices with existing geometry. Paths need
at least two vertices; regions need at least three. A new or changed region border
must not cross itself. An older region that breaks this rule still opens; correct its
border when you next change it.

Select a path and choose **Feature actions > Edit appearance…** to select its stroke width,
colour, and line pattern. Available patterns are **Solid**, **Dotted**,
**Short Dash**, **Long Dash**, and **Dash Dot**. The chosen pattern applies to
the whole path and is saved as part of its global feature style.

(draw-neighboring-region)=

## Draw a neighboring region

Use an existing region's border to shape a new region without tracing its vertices.
The new shape is your drawn outline minus the existing region's filled area.

1. Move to the intended viewing date and select the existing region.
2. Choose **Feature actions → Draw neighboring region**. The source region must
   be visible, unlocked and present at the viewing date.
3. Draw an outline that overlaps its border. Space-pan and wheel zoom still work;
   **Trace border** remains available while drawing.
4. Choose **Preview new region** to inspect the remaining area, then **Use result**.
5. Choose **Confirm** and link the new region to an unplaced Entity/Event or create
   one. The completed save is one undoable operation.

The strip identifies the source and captured date. **Back to drawing** restores
the original outline so you can continue adding vertices. To replace earlier
vertices, cancel and start again. Canceling the object picker or a failed save keeps your draft.
In the preview or accepted-result step, **Escape** returns to drawing; a further
**Escape**, or **Cancel neighbor**, discards the whole draft. Playback pauses before
asking you to resolve a date change. An active Trace step
owns Enter/Escape first. Changing map, world or viewing date asks you to resolve
the unfinished neighbor. If the source border changes, preview again before saving.

(help-inspect-neighbor-region)=

> Draw neighboring region subtracts the selected region's displayed shape at the
> captured viewing date from your outline. Preview new region shows the remainder;
> Use result accepts only the working copy. Confirm links and saves the new region.
> Back to drawing restores the outline; canceling linking or a failed save keeps it.
> The source is unchanged. The new region has its own Base Geometry and does not
> follow later source edits. Existence dates are separate; none are added for you.

If the source splits your outline, the preview shows every piece and states how many
separate parts the new region will have. **Use result** keeps them all as one region.
Empty or invalid results cannot be accepted.
If there is no overlap, return to drawing and cross the source border.
View the saved regions together to verify their shared edge. Undo removes the new
region; when its linked object was created with it, that creation is undone too.

(help-map-historical-geometry)=

## Dated path and region geometry

Historical geometry lets one map feature have different shapes at different dates.
**Base Geometry** supplies its shape before the first dated state.

1. Move the Timeline playhead to the date of the change.
2. Select the region or path.
3. Choose **Feature actions → Edit border at current date** or **Edit path at current date**.
4. Edit the working copy, then choose **Confirm** or press **Enter** on the map. **Cancel** or **Escape** discards the edit.
   When a button or list has the keyboard focus, **Enter** uses that control instead.

While editing a path, choose **Smooth Path** to round its corners. You can
adjust the new points before you **Confirm** the draft or **Cancel** it.

View a date before the change, then return to its date to verify both shapes.
Use Undo if the accepted state is wrong. Do not change visibility dates to
repair the vertices of a historical border.

At an existing state’s exact date, this edits that state. At another date, Kraken
prepares a new state from the shape currently shown. Confirming saves the change as one
undoable operation.

The latest applicable state remains in effect until the next state. Shapes switch at
their dates; they do not gradually morph.

To change the undated shape, right-click the region or path and choose **Edit Base
Geometry**. It is also in **Feature actions**, at any viewing date.

Use **Manage historical borders…** or **Manage historical paths…** to change when a
state applies or delete a dated state. Deleting a state reveals the preceding shape.

**Example:** To record a border change in 962, go to the intended date in 962 and edit
the border there. Earlier dates keep their earlier shape.

Geometry changes do not change **Exists from / Exists until**. Appearance, labels and
layer assignment remain global.

**Related:** {ref}`Feature visibility <help-map-visibility>` · {ref}`Timeline viewing
<help-timeline-viewing>` · {ref}`Map features <help-map-features>`

(help-control-map-historical-geometry)=

> Base Geometry is the undated shape used before a dated geometry state takes effect. A dated state replaces the border or path from its effective date until a later state takes over. Edit the border at the current date to work on the playhead's historical shape; manage historical states to choose Base Geometry or a dated state deliberately. Changing a shape does not set Exists from or Exists until. Those controls govern whether the feature exists, independently of its vertices. Inspecting a state leaves the current selection and unfinished working copy intact.

Base Geometry cannot be deleted, and two geometry states cannot fall in the same second. Point
markers use ordinary positions or trajectories rather than dated border states.

### Let a border follow an Event

A dated state can take its date from an Event, so it moves when the Event does.

1. Choose **Manage historical borders…** or **Manage historical paths…**.
2. Select the dated state, then **Change timing…**.
3. Choose **With an Event**, then the Event, its start or end, **After** or **Before**,
   and the days, hours, minutes and seconds.
4. Check **Applies from**, then choose **Save**. Each save is one undoable change.

The row then says what the state follows, for example “2 days after the end of Treaty
of Northwatch”. To stop following, choose **Change timing… → On a date** and **Save**.
The state keeps its date; you can change it afterwards.

The Event needs a date that names at least the day, without “about” or other
uncertainty. **Change timing…** says why when an Event cannot be used. For a repeating
Event, the border follows the Event’s own date, not its repeats.

Following never restricts the Event. When you change an Event, **Review date changes**
lists the borders that move and any that stay, with the reason. A state stays where it
is, and its link pauses, if the Event no longer gives an exact date, loses the followed
end, or would put two states of one feature in the same second. Deleting the Event
keeps the border dates and removes the links.

### Cut an area out of a region

Use **Cut this region** while editing an existing region. The region where you
start the cut is always the one that changes. Draw an area to remove, or use
another region as the cutter. The operation subtracts that area from the edited
region (Difference); other regions stay unchanged.

1. Start editing the region's border at the intended date, or choose Base Geometry
   in **Manage historical borders…**.
2. Choose **Cut this region**. Check the **Cutting [region name] only** caption.
3. Choose **Draw area to remove** to outline a temporary cut area, or
   **Choose cutting region** to choose another region. The latter is labeled
   **Cut using this region (unchanged)**. For example, cutting Forest using Lake
   removes Lake's overlap from Forest; Lake stays unchanged. Drawing an area
   likewise removes it from Forest without creating or changing another region.
4. Choose **Preview cut**. Review the named region and area that remains, then
   choose **Use cut**.
5. Choose **Confirm** to save the edited border as one undoable change.

(help-inspect-region-cut-cutter)=

> Cut using this region (unchanged) supplies a copied shape to subtract from the
> region named in Cutting [region name] only. The edited region is the one cut.
> Drawing a cut area also removes it from that edited region only.
> For a dated edit, candidates use their shape and existence at that edit's date;
> Base Geometry uses their undated shapes. The source region stays unchanged.
> Preview cut shows the result; Use cut accepts it into the working copy but does
> not save it. Confirm saves the parent border edit. Cancel cut or Escape discards
> the cutter and keeps the parent edit open; a further Escape discards that edit.

An invalid cut or a cut that removes the whole region cannot be accepted. Cancel the
cut and choose a different cutter. An area wholly inside the border becomes a hole;
a cutter crossing the outer border trims the outline. A cut right through the region
splits it: the preview states the number of separate parts, and all of them stay in
the same region. Later dated shapes remain unchanged.

### Change the parts and holes of a region

One region can have several separate parts, such as a mainland and its islands. All
parts share the region's name, appearance and linked Entity or Event.

1. Start editing the region's border at the intended date, or choose Base Geometry
   in **Manage historical borders…**.
2. Open **Parts and holes**. It opens by itself when a region has several parts.
3. Make the change:
   - To add an area, choose **Add part**, click at least three points on the map,
     then choose **Use part**. Draw inside a hole to add an island in a lake.
   - To remove an area, choose it in the list, then choose **Remove part**.
   - To fill a hole, choose it in the list, then choose **Remove hole**.
4. Drag the vertices of any part or hole to adjust its border.
5. Choose **Confirm** to save all changes as one undoable operation.

(help-inspect-region-piece)=

> Part or hole to remove lists every separate part of the region and the holes in
> each part. Choosing one highlights it on the map and changes nothing. Remove part
> deletes the chosen area; Remove hole fills the chosen hole. Both change only the
> working copy until Confirm saves the border edit. A region keeps at least one part.
> Parts that overlap or share a border merge into one when you save; Kraken names
> them and previews the merged shape first. Parts that touch only at a point stay
> separate.

**Cancel part** or **Escape** discards the part you are drawing and keeps the border
edit open; a further **Escape** discards that edit. To avoid an announced merge, move
the parts apart before you choose **Confirm**.

(help-map-visibility)=

## Temporal visibility

Visibility dates describe when a marker, path or region is present. They are independent
of its shape and ordinary layer visibility.

1. Select the feature on the map or in **Layers**.
2. Choose **Feature actions → Visibility dates…**.
3. Set **Exists from** and **Exists until**. Choose **Manual date**, a named
   **Event**, **Date not known**, or **Unbounded** independently for each side.
4. Confirm the changes.

View dates on either side of an exact boundary to check the result. If the
feature disappears, find it in Layers and use **Jump to valid time**; it has
not been deleted. Reopen **Visibility dates…** to correct a boundary.

**Date not known** means the boundary is unresolved. **Unbounded** means there is no
limit on that side. Partial dates retain their precision; uncertain presence is marked
with reduced opacity and `(?)`.

The start is inclusive and the end is exclusive. With exact boundaries, a feature is
present at its start but absent at its end transition.

Features outside their dates remain available in Layers with a clock badge and dimmed
name. Use **Jump to valid time** to inspect one. An eye-slash instead indicates manual
hiding.

**Example:** An old fortress ceases to exist when its replacement begins. Give the old
feature an end boundary matching the replacement’s start to avoid an overlap or gap.

### Follow a foundation or destruction event

Choose the Foundation Event for **Exists from** and the Destruction Event for
**Exists until**, then confirm with **OK**. The feature follows those Events when
their dates change. Reopening this editor retains the references; renaming an
Event updates its displayed name without changing the binding.

The default endpoint is **Occurrence / start**. Open **Endpoint and offset…** to
choose **Authored end**, a constrained date, or a signed offset. An Event's
authored end date takes precedence over its duration. Otherwise, a positive
duration determines the end relative to its uncertain start. An Event without
either has no known end: the reference stays unresolved until that information
is authored or you choose another boundary.

**Date before endpoint** and **Date after endpoint** record an independently
unknown boundary strictly before or after the shifted endpoint. They do not
mean “switch visibility at this Event.” **At event endpoint** shares the actual
transition. Use that choice when an old feature ends exactly when its successor
begins. Equal dates on different Events do not assert a shared transition.

Offsets can use fractional **Lore days**, whole **Calendar months**, or whole
**Calendar years**. Calendar offsets use the bound calendar's actual months,
leap rules and year variants; a month is not a fixed number of days. If the
target day or month does not exist, the binding remains unresolved. For coarse
dates, every possible occurrence must shift validly: a year-only date plus one
month can therefore remain unresolved until you refine its date.

**Use Playhead** instead copies a fixed exact lore date. It does not follow an
Event when that Event moves. A manually entered day or year retains its supplied
precision; it is not silently converted into an exact instant.

Group and feature dates apply together. A parent ending at the same uncertain
Event where its child begins has no joint presence. An empty interval is not an
occurrence; change its boundaries rather than expecting it to appear briefly.

Deleting a referenced Event is blocked while Map, Relation, Event, or chronology
references still use it. Replace or remove those references deliberately first.
Removing a referenced Event end is blocked in the same way.
Missing calendars and unsupported date metadata also remain saved, with an
explanation. Replace a boundary deliberately to change its meaning.
For an unsupported whole-window format, explicitly choose both boundary modes
to replace that format; changing only one side preserves it unresolved.

Event bindings resolve within ±10¹² lore days. At distant dates, a second or a
small fractional offset may be too fine for the stored coordinate to represent.
Kraken reports that limitation instead of inventing precision. **Jump to valid
time** is unavailable when no definitely valid date is known.

Changing existence dates does not redraw a border or path. Use historical geometry for
shape changes.

**Related:** {ref}`Historical geometry <help-map-historical-geometry>` · {ref}`Timeline
viewing <help-timeline-viewing>` · {ref}`Map features <help-map-features>`

(help-control-map-visibility)=

> Exists from and Exists until describe when a map feature is present, independently of its border or path geometry. An unknown boundary records unresolved timing; an unbounded side has no limit. Exists until is an exclusive boundary, so the feature is no longer present at that transition. Choose a date or boundary meaning appropriate to the world instead of changing geometry to hide a feature. A dated geometry state changes its shape, not its existence dates. Inspection does not move the playhead, toggle a layer or apply an unfinished map edit.

(help-inspect-map-anchor-options)=

**Endpoint and offset…** — Reveal the event endpoint, constrained-date meaning,
signed offset and unit. Collapsing these options retains their authored values.

(help-inspect-map-anchor-endpoint)=

**Event endpoint** — Follow the Event's occurrence/start or its authored end.
An authored end date takes precedence over a duration. Without either, an end
binding stays unresolved; it never falls back to the start.

(help-inspect-map-anchor-relative)=

**Boundary date** — At the endpoint shares its transition. Before/after means an
independently unknown date strictly before/after the endpoint plus offset.
These constrained dates do not share an identity merely because their Event matches.

(help-inspect-map-anchor-offset)=

**Signed offset** — Shift the selected Event endpoint before applying the chosen
boundary-date meaning. Zero retains the original transition. Lore days can be
fractional; calendar months and years must be whole numbers.

(help-inspect-map-anchor-unit)=

**Offset unit** — Choose lore days, calendar months or calendar years. Calendar
offsets follow the bound calendar. Invalid target dates remain unresolved,
including when only some possible occurrence dates would be invalid.

(help-inspect-map-visibility-scroll)=

**Visibility date fields** — Scroll to reach advanced boundary options. OK and
Cancel remain outside the scrolling fields; scrolling does not apply the draft.

Group dates apply to their vector features. **Use Playhead** copies the active lore date
into either boundary.

### Ghosts, locking and uncertain presence

**Temporal Ghosts** is an optional, session-only authoring view. It shows
outside-time features as faint dashed shapes while still respecting manual,
group, and zoom hiding. Ghosts can be selected, but cannot be dragged or edited
directly; use their menu to jump to a valid date, change validity, or reveal the
feature in Layers.

Use the lock icon at the right of a point marker, path, or region in the layer
tree to protect it from map interaction. You can also select it in Layers or on
the map and choose **Feature actions > Lock**, or right-click the unlocked feature and
choose **Lock**. A locked feature remains visible and shows its hover tooltip,
but cannot be selected, opened, or moved on the map.
Selecting a locked feature in Layers exposes **Feature actions > Unlock**.
Right-clicking it also offers only **Unlock**. Layers keeps hidden and absent
features available: visibility-date management remains accessible, while edits
requiring a visible canvas representation explain that prerequisite.

Trajectory dates continue to answer where an entity would be. Temporal
validity separately decides whether it exists on the map. A normal selected
route disappears with an invalid owner, while an already-open trajectory or
geometry editing session remains visible as an authoring aid. Playhead-aware
spatial generation also excludes features that do not exist at the requested
date.
When the owner's presence is possible or unknown at the playhead, a normal
selected route stays visible with reduced opacity and a tooltip explaining the
uncertainty; `(?)` marks its keyframe labels.

(help-map-trajectories)=

## Create or edit a trajectory

A trajectory places an Entity marker at different locations over time. It records
movement or changes of location without changing the Entity’s written description or
relations.

1. Select an Entity marker and choose **Feature actions → Create journey**.
2. Place the second location, move the Timeline to its later arrival date, then choose **Accept Second Location**.
3. Add further locations as needed.
4. Choose **Apply** to save the complete journey as one undoable change, or **Cancel** to discard it.

Move the playhead across the saved route to verify the recorded locations.
Changing the view during this check does not edit a location's date.

For an existing journey, choose **Edit journey**. Changes remain in a working copy until
you apply them. Event markers cannot have trajectories.

**Timed locations** carry dates you explicitly record. **Route points** shape the path
between them, with dates calculated from distance. Moving the Timeline alone does not
change a location’s date; use **Edit Date** or **Use Playhead** deliberately.

Choose **Travel** for movement along a route. Matching consecutive positions record a
**Stay**. **Relocation** holds the previous position until the next date, then switches
immediately without implying a travelled route.

**Example:** Record Ada at her court, travelling to a fortress, then staying there. If
the evidence establishes only a later location without a known route, use Relocation.

Before the first dated location, the ordinary marker position applies. After the last,
the final location is retained. Feature visibility dates still determine whether the
marker is present.

**Related:** {ref}`Map features <help-map-features>` · {ref}`Timeline viewing
<help-timeline-viewing>` · {ref}`Feature visibility <help-map-visibility>`

### Edit the working copy

- Drag a dated point to change its position.
- Choose **Add Location** to add a point at the playhead. It begins at the
  entity's resolved position at that date. Leave it there to record a stay, or
  drag it to a new place.
- Drag a midpoint handle to insert a new dated point between two existing
  travel locations when you want to shape the route. Midpoint handles create
  **Route points** whose dates are calculated automatically from path distance.
- Select a point and choose **Edit Date** to change when the entity reaches it.
  Opening the date controls does not move the timeline.
- Choose **Use Playhead** before or during date editing to copy the current
  timeline position into the selected point. Moving the timeline by itself
  never changes a keyframe date.
- Select a point and choose **Set Start Anchor**, then select a later point and
  choose **Equalize** to preview evenly timed travel over that section.
- Choose **Equalize Whole** to preview even timing across the complete route.

### Timed locations and route points

**Timed locations** carry authoritative dates. Departures, arrivals, stops,
and other historically meaningful positions should remain timed locations.
Editing either end of a Travel leg automatically recalculates every Route point
between them while preserving the path and the opposite endpoint.

**Route points** shape a Travel leg without creating dates that must be edited
individually. Moving a Route point recalculates its date and the other Route
points in that leg by cumulative distance. Choose **Make Timed Location** when
a calculated point becomes historically significant.

To simplify an existing densely timed route, set a timed start location,
select a later timed location, and choose **Make Intermediate Automatic**.
ProjektKraken keeps the endpoints and converts every point between them into
automatically timed Route points. Relocations cannot contain Route points.

### Travel, stays, and relocation

Each point after the first has an **Arrival from previous** setting:

- **Travel** moves the marker steadily from the previous location to this one.
  Different intervals and distances naturally produce different average
  speeds.
- **Stay** is shown automatically when consecutive locations have the same map
  coordinates. It records that the entity remained there for the interval.
- **Relocation** keeps the marker at the previous location until this point's
  exact date, then switches immediately. The broken connector marks a change
  of place without implying a travelled route. This is useful for teleporting,
  an off-page voyage whose path is deliberately unspecified, or records that
  only establish where someone was at two different times.

The selected segment shows its duration, map distance, and average speed.
Calibrated maps use the calibrated unit; otherwise distance and speed are
relative map values. A stay reports speed as `0`. A relocation reports `—`
because no travelled path or meaningful speed is known.

Speed equalization is available only when every selected segment is Travel and
changes location. A stay has no distance to distribute, and a relocation has
no route whose speed can be inferred, so ProjektKraken explains the conflict
instead of inventing timing.

### Change dates without changing the route

Route order is explicit. During **Edit Date**, the allowed dates
between the previous and next points are shown, and a value outside those
bounds is rejected. This lets you change segment speeds without accidentally
changing which locations come first.

The date editor shows the original date, proposed date, allowed range, and
current timeline playhead separately. **Use Playhead** is available only when
the displayed playhead date fits the allowed range. If it does not, the editor
explains which boundary the playhead must cross instead of silently rejecting
the button press.

Choose **Shift this and later** after changing a date to move that point and
every later point by the same amount. Later journey and stay durations remain
unchanged. A backward shift that would cross the preceding point is rejected.

Review the proposed dates before applying speed equalization. Choose **Apply**
to save the complete trajectory as one undoable change, or **Cancel** to discard
the working copy. Applying or cancelling an equalization preview returns you to
the trajectory session; it does not save or close the session by itself.

Before the first dated location, the ordinary marker position is shown. The
track activates on the first location's exact date and retains the final
location after the last date. A one-location track follows the same rule: the
ordinary position appears before its date, then its recorded location is held.
The ordinary marker can be moved before the first date. This changes its
pre-trajectory position without drawing a route to the first location. From
the first date onward, the playback marker cannot be dragged; open the editor
and move the dated locations instead.

If a date would overlap another point, ProjektKraken keeps the working copy
open and explains the conflict. Correct the date or cancel the date edit before
applying the trajectory.

Deleting a final trajectory location shows a warning. For a saved trajectory,
confirming the warning prepares its removal; choose **Apply** to save that
removal, or **Cancel** to keep the saved trajectory unchanged.

**Cancel Date** restores the date from before that date edit and leaves the
timeline where it is. Cancelling the complete trajectory likewise discards the
route changes without moving the timeline.

(help-map-layers)=

## Work with layers

The layer panel groups markers, features, and rasters. You can:

- create and rename groups;
- show or hide a layer or group;
- move content within the hierarchy;
- edit layer properties;
- delete a subtree with a preview of affected content.

Structural layer changes participate in undo and redo.

### Change one feature or a whole group

1. Select a marker, path or region on the map or in **Layers**.
2. Choose **Feature actions > Feature properties…** for its name, manual
   visibility, opacity, notes and zoom visibility. Use the other Feature actions
   for appearance, icon size, journeys, geometry or visibility dates.
3. Check the target name and containing group path before accepting with **OK**.
   Choose **Cancel** to leave the settings unchanged.

To change a collection, select its group in Layers and choose **Group actions >
Group properties…** or **Group visibility dates…**. The scope caption counts all
descendant features and map layers, including hidden items. Group settings apply
to current contents and items added later, even when the group contains only one
feature. Raster and Base map selections name their own properties actions.

The opacity control below the tree names its selected target. Feature opacity
affects one feature; group opacity multiplies the local opacity of its contents.
For example, 50% feature opacity within a 50% group produces 25% combined opacity
before any temporal presentation effects. Parent visibility, zoom limits and
group dates also restrict a feature; enabling it locally does not bypass them.
The editors show the contributing group names and values.

These settings govern map representations. **Name in Layers** changes the tree
label only. The separate **Rename…** action for a feature also synchronizes its
marker label and linked entry. Group names organize the map.
After accepting, check the selected feature and a neighboring feature, or the
group's contents. Use **Undo** if the scope was wrong.

(help-map-raster)=

## Add raster layers

Create a raster from the layer panel and choose its purpose:

- **Discrete** for categories such as biomes or political control.
- **Continuous** for values such as elevation, rainfall, or temperature.
- **RGBA** for a painted visual overlay.

Select the Base state or a dated state before painting. Available tools depend
on the raster mode and can include brush, fill, gradient, sample, and
eyedropper. Wait for the visible save state before switching targets or closing
the world.

Raster strokes are undoable in the current session. Structural and destructive
raster operations use persistent command history.

## Dated raster states

A raster has an undated Base state and may have dated states. At the current
playhead time, ProjektKraken resolves the latest applicable state. Use
**Create Editable State** when you want to branch from the currently visible
state without changing the Base raster.

(master-and-detail-maps)=
(help-map-hierarchy)=

## Independent and detail maps

Each new map is independent. Attach it to another map to make it a detail map;
its image appears as a footprint on that parent. Several independent hierarchies
can coexist. Only registered maps are geographically connected.

### Change a parent while keeping geographic placement

The maps must already belong to the same registered hierarchy. Saved alignments
determine the new placement; choose the destination yourself.

1. Open **Map settings > Manage Map Hierarchy…** and select the map to move.
2. Choose **Attach or change parent…** and choose its new parent.
3. Leave **Keep geographic placement** selected and choose **Change parent**.
   The relationship saves as one reversible change. The current canvas and
   viewport stay in place; the hierarchy and saved footprints refresh.

One Undo restores the exact previous parent and placement, including after
reopening the world. Descendants keep their geographic placement too.

The option is unavailable when maps have no shared registered ancestor, an
alignment is missing or invalid, or preserving placement would require skew or
an unreliable calculation. The picker explains the reason. Choose manual
placement below instead. Kraken does not infer alignment from the images.
For the current parent, clear **Keep geographic placement** to edit manually.

(attach-or-change-a-parent)=

### Attach or place a map manually

1. Open **Map settings > Manage Map Hierarchy…** and select the map to move.
2. Choose **Attach or change parent…** and choose its parent. Clear
   **Keep geographic placement** if it is selected, then choose
   **Place on parent map**. The parent canvas opens with an unsaved image preview.
3. Drag the body to move, a corner to scale, or the round handle to rotate.
   Arrow keys nudge; Shift increases the nudge. Bracket keys rotate by five degrees.
4. Use **Image opacity** to compare landmarks, **Reset rotation** to return to
   zero, or **Zoom to footprint** to inspect the placement. **Lock placement while
   comparing** temporarily prevents movement; unlock it to adjust again.
5. Choose **Apply** or press Enter on the canvas to save the relationship and
   placement together. One Undo restores the previous hierarchy and placement.

The saved footprint stays visible on the parent for inspection. Click it to open
the detail map.

**Cancel** or Escape on the canvas discards the preview without changing saved
relationships and returns to the map where placement began. **Place on parent
map** opens a preview; **Apply** saves it. A failed save retains the preview for
correction.
Changing maps or worlds with an unfinished placement uses the same **Apply /
Keep editing / Discard** safeguard as other protected map edits.

The current map also has a direct **Attach or change parent…** action in
Map settings. The parent picker excludes the moved map, its descendants and
choices that would exceed the current five-level limit. Moving a hierarchy
changes only the moved map's relationship: descendants, markers, layers, raster
content, trajectories, historical geometry and calibrated distances stay intact.
Keeping geographic placement uses the saved alignments; manual placement changes
the image's location explicitly. Registration does not recalibrate either map.

### Reorganize and navigate

In **Manage Map Hierarchy…**, select a detail map and choose **Make independent**
to detach it with its descendants, or **Edit placement** to adjust its current
footprint. Detachment is one undoable action. **Navigate to map** opens the selected
map. Deletion remains guarded while a map has descendants; move or detach them first.

Click a saved footprint to enter its detail map. Use the parent button or a
breadcrumb segment to return through its connected ancestry. Returning to a map
restores its previous viewport where available. The selector also opens any map,
including independent roots. **Show Footprints** controls the visibility of saved
footprints across maps on this installation. Kraken restores your choice when
you restart. A new placement preview appears while you edit it, even when saved
footprints are hidden.

(help-map-connected-features)=

### View features from connected maps

Open **Map settings** and enable **Show connected map features**. The canvas
shows read-only points, paths and region outlines from maps in the same registered
hierarchy. Nothing is
copied into this map or its Layers tree. Disable the option to hide them.

A location authored on the viewed map takes precedence, even when hidden. Other
sources must agree on the location; conflicting eligible placements are omitted.
Open **Map settings > View projection issues…** to see the affected source maps.
Unrelated roots are never projected. Locations outside this map are not shown.

By default, smaller-map detail stays hidden on a broader map. Enable **Include
smaller-map detail** deliberately to include it. Source-layer visibility, inherited
dates, opacity and scale limits still apply. The viewing playhead resolves moving
locations before projection, including step segments and the base location before
the first dated point. Ambiguous or invalid tracks are omitted with an explanation.

Projected points show their names below their symbols. Hover a projected
feature for its source. Select it and press Enter, or
double-click it, to open the source map through the usual protected-edit safeguard.
Edit the authored feature there; moving or deleting the projection is unavailable.
These display choices last for the current application session.

Paths and regions use the geometry effective at the viewing playhead. Regions
retain their holes and all disconnected pieces after clipping to this map; paths
can leave and re-enter without connecting separate visible fragments. Outlines
distinguish these read-only projections from authored features. Zooming may
simplify the display within half a screen pixel while preserving components and
holes. It never simplifies or clips the saved source geometry. Base Geometry and
dated replacements remain available for editing on the source map.

(help-map-projection-issues)=

**View projection issues** explains incompatible alignments, ambiguous tracks and
disagreeing source placements. It does not choose a source or repair saved data.
Correct the authored placements on their source maps, then view the result again.

(help-map-calibration)=

## Calibration and queries

Choose **Map settings > Scale and distance calibration…** to enter a known map
width or calibrate by measuring a known distance. Calibration affects displayed
measurements and the scale bar; it does not resample the map image or raster.

ProjektKraken assumes every map is north-up. Spatial context evaluates point
markers at their position, paths along their full line, and regions across
their full boundary and area. For dated paths and regions, it uses the geometry
resolved at the requested date. Feature anchors remain responsible for labels
and selection but do not stand in for an extended feature during spatial
comparisons. If extended geometry is invalid, Kraken omits the affected spatial
claim instead of approximating it from the anchor.

Cross-layer spatial queries compare compatible raster layers at a selected
location. Review the layer purpose and value range before interpreting a
result.

## Map changes by AI assistants

An AI assistant can create maps, layers, features and dated shapes if you allow it.
See [Let an assistant change maps](local-ai-access.md#let-an-assistant-change-maps).

## Tips and gotchas

- Map coordinates are normalized so content remains aligned when the view is
  resized.
- A detail map can have its own markers independently of the parent map.
- Trajectories are edited as a complete route, so one undo restores the whole
  route rather than only its last point.
- Deleting a map, group, or raster can affect nested content; read the
  confirmation summary carefully.

(help-map-icons)=

## Choose and manage map icons

Choose an icon for a selected point marker, or open the Icon Library to manage reusable
artwork. Imported icons are copied into the world’s assets. Changing an icon changes
appearance, not the linked entry, location or existence dates.

## Interface control reference

These explanations describe the software operation. Inspecting a control does not run it or read your entered values.

(help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-self-state-list)=

**Geometry states** — Review Base Geometry and dated border or path states. Selecting a
row chooses the state for the adjacent actions.

(help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-edit-button)=

**Edit geometry** — Prepare the selected geometry state for editing on the map. Confirm
or cancel its working copy separately.

(help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-date-button)=

**Change timing** — Choose when the selected dated state takes effect: on a date you
enter, or with an Event. Base Geometry remains the undated fallback.

(help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-delete-button)=

**Delete geometry state** — Remove the selected dated geometry state after confirmation.
This differs from deleting the feature itself.

(help-inspect-src-gui-dialogs-feature-geometry-states-dialog-featuregeometrystatesdialog-init-close-button)=

**Close geometry history** — Close the geometry-state manager without starting another
geometry edit.

(help-inspect-geometry-timing-mode)=

**On a date or With an Event** — On a date keeps a date you choose. With an Event takes
the date from an Event and moves with it. A state that already follows an Event shows
its link; choosing On a date stops following and keeps the current date.

(help-inspect-geometry-timing-event)=

**Event and followed end** — Choose the saved Event and whether to follow its start or
end. An Event without an end cannot be followed by its end.

(help-inspect-geometry-timing-offset)=

**Offset from the Event** — Choose After or Before, then whole days, hours, minutes and
seconds. Calendar months and years are not offered, because their length varies.

(help-inspect-geometry-timing-actions)=

**Save or Cancel** — Save applies the date shown as one undoable change. It is
unavailable until the date can be used and something differs. Enter saves only when
Save has the keyboard focus. Cancel or Escape returns to the list of states without
saving.

(help-inspect-src-gui-dialogs-icon-metadata-dialog-iconmetadatadialog-init-self-name-edit)=

**Icon name** — Name this project icon for identification in the icon library.

(help-inspect-src-gui-dialogs-icon-metadata-dialog-iconmetadatadialog-init-self-category-edit)=

**Icon category** — Assign a library category to help find this icon. This does not
change the linked world entry's type.

(help-inspect-src-gui-dialogs-icon-metadata-dialog-iconmetadatadialog-init-self-diameter)=

**Native icon diameter** — Set the icon's reference diameter used by marker sizing.

(help-inspect-src-gui-dialogs-icon-metadata-dialog-iconmetadatadialog-init-self-anchor-x)=

**Horizontal anchor** — Set the artwork's attachment point from left to right. The
anchor changes placement relative to the map coordinate.

(help-inspect-src-gui-dialogs-icon-metadata-dialog-iconmetadatadialog-init-self-anchor-y)=

**Vertical anchor** — Set the artwork's attachment point from top to bottom. This is
independent of the feature's saved map coordinate.

(help-inspect-src-gui-dialogs-icon-metadata-dialog-iconmetadatadialog-init-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-icon-picker-dialog-iconpickerdialog-setup-ui-self-search)=

**Search** — Find matching items in IconPicker. Searching changes the displayed matches
without editing their content.

(help-inspect-src-gui-dialogs-icon-picker-dialog-iconpickerdialog-setup-ui-self-category)=

**Icon category** — Filter the icon library by category without changing icon metadata.

(help-inspect-src-gui-dialogs-icon-picker-dialog-iconpickerdialog-setup-ui-self-import-btn)=

**Import Icons…** — Add one or several SVG, PNG, JPEG or WebP icons.

(help-inspect-src-gui-dialogs-icon-picker-dialog-iconpickerdialog-setup-ui-self-status)=

**Icon import status** — Read import progress or errors. This status is read-only.

(help-inspect-src-gui-dialogs-icon-picker-dialog-iconpickerdialog-setup-ui-close)=

**Close icon library** — Close the icon picker without choosing another icon.

(help-inspect-src-gui-dialogs-icon-picker-dialog-iconpickerdialog-make-icon-button-button)=

**Choose icon** — Choose this library icon for the requesting marker. In library-
management mode, inspect or manage it without assigning a marker.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-name)=

**Name in Layers** — Change the named target's tree label only. The separate
Rename action for a feature also synchronizes its marker label and linked entry.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-visible)=

**Layer visibility** — Show or hide this layer. Hiding does not delete its features or
change their existence dates.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-opacity)=

**Layer opacity** — Set how strongly this layer is drawn over the layers beneath it.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-notes)=

**Layer notes** — Add notes about this layer for later reference and supported context
use.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-exclusive)=

**Exclusive group** — Allow only one child layer in this group to be visible at a time.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-min-zoom)=

**Minimum zoom** — Set the minimum view zoom at which this layer is shown. This is a
display limit, separate from existence dates.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-max-zoom-enabled)=

**Maximum zoom limit** — Enable an upper zoom limit for displaying this layer.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-self-max-zoom)=

**Maximum zoom** — Set the upper view zoom at which this layer is shown. This does not
resize its saved geometry.

(help-inspect-src-gui-dialogs-layer-properties-dialog-layerpropertiesdialog-init-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-map-edit-transition-dialog-mapedittransitiondialog-init-self-apply-button)=

**Apply map edits** — Save the current map working copy before continuing the requested
transition.

(help-inspect-src-gui-dialogs-map-edit-transition-dialog-mapedittransitiondialog-init-self-keep-button)=

**Keep editing** — Stay in the current map operation with its working copy intact.

(help-inspect-src-gui-dialogs-map-edit-transition-dialog-mapedittransitiondialog-init-self-discard-button)=

**Discard map edits** — Discard the map working copy and continue the requested
transition. Saved feature data is retained.

(help-inspect-src-gui-dialogs-map-object-picker-dialog-mapobjectpickerdialog-init-self-search-edit)=

**Find entry for map** — Search existing entries to choose which one a map feature will
represent.

(help-inspect-src-gui-dialogs-map-object-picker-dialog-mapobjectpickerdialog-init-self-new-location-button)=

**New Location** — Create a Location Entity for this map placement. This is separate
from adding a dated journey location.

(help-inspect-src-gui-dialogs-map-object-picker-dialog-mapobjectpickerdialog-init-self-new-entity-button)=

**New Entity** — Open Entity creation for this map placement.

(help-inspect-src-gui-dialogs-map-object-picker-dialog-mapobjectpickerdialog-init-self-new-event-button)=

**New Event** — Create an Event for this map placement.

(help-inspect-src-gui-dialogs-map-object-picker-dialog-mapobjectpickerdialog-init-self-results-list)=

**Map entry results** — Choose an existing Event or Entity for the new map feature.

(help-inspect-src-gui-dialogs-map-object-picker-dialog-mapobjectpickerdialog-init-self-cancel-buttons)=

**Cancel buttons** — Cancel this MapObjectPicker operation without accepting its pending
changes. This is separate from applying or saving them.

(help-inspect-src-gui-dialogs-raster-notes-dialog-rasternotesdialog-init-self-text-edit)=

**Text edit** — Add notes about this raster layer….

(help-inspect-src-gui-dialogs-raster-notes-dialog-rasternotesdialog-init-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-raster-orphan-warning-dialog-rasterorphanwarningdialog-init-ref-list)=

**Raster references** — Review raster layers that still refer to the entry being
deleted. Choose whether those references should also be removed.

(help-inspect-src-gui-dialogs-raster-orphan-warning-dialog-rasterorphanwarningdialog-init-self-btn-remove-and-delete)=

**Delete + Remove refs** — Delete the entity and remove its mapping from all raster
layers.

(help-inspect-src-gui-dialogs-raster-orphan-warning-dialog-rasterorphanwarningdialog-init-self-btn-delete-anyway)=

**Delete anyway** — Delete the entity but leave the raster mappings as orphaned entries.

(help-inspect-src-gui-dialogs-raster-orphan-warning-dialog-rasterorphanwarningdialog-init-self-btn-cancel)=

**Cancel deletion** — Keep the entry and its raster references by cancelling this
deletion.

(help-inspect-src-gui-dialogs-raster-query-dialog-rasterquerydialog-build-ui-btn-add)=

**Add query condition** — Append another raster-layer condition to the spatial query.

(help-inspect-src-gui-dialogs-raster-query-dialog-rasterquerydialog-build-ui-self-btn-remove)=

**Remove query condition** — Remove the last condition from the query draft. This does
not delete raster data.

(help-inspect-src-gui-dialogs-raster-query-dialog-rasterquerydialog-build-ui-btn-box)=

**Box** — Review the dialog’s choices, then use its acceptance or cancellation action.
Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-register-detail-map-dialog-registerdetailmapdialog-init-self-parent-combo)=

**Parent map** — Choose the parent map for this detail map. The relationship supports
navigation between the maps. Choose **Change parent** to save with the existing
geographic placement, or **Place on parent map** to review a manual preview.

(help-map-parent-keep-placement)=

**Keep geographic placement** — Use the saved alignments in a shared hierarchy
to keep this map and its descendants in the same geographic position. The picker
explains why this is unavailable for an unrelated or unsupported alignment.
Clear it to place the image manually. **Change parent** saves one undoable change;
**Place on parent map** opens a preview that saves only when you choose **Apply**.

(help-inspect-src-gui-dialogs-register-detail-map-dialog-registerdetailmapdialog-init-buttons)=

**Change parent / Place on parent map / Cancel** — **Change parent** saves the
selected relationship while keeping geographic placement. **Place on parent map**
opens an unsaved preview for manual alignment. **Cancel** leaves the relationship
unchanged. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-temporal-validity-dialog-temporalvaliditydialog-init-self-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-dialogs-temporal-validity-dialog-temporalvaliditydialog-optional-date-enabled)=

**Existence boundary** — Enable a date boundary for this feature. With no boundary on
this side, existence is unbounded on that side.

(help-inspect-src-gui-dialogs-temporal-validity-dialog-temporalvaliditydialog-optional-date-mode)=

**Boundary meaning** — Choose how the existence boundary relates to its date. This
affects presence at the boundary, independently of geometry states. A named Event
follows its occurrence/start or authored end when that Event changes. A manual
date stays fixed; Date not known and Unbounded remain distinct choices.

(help-inspect-src-gui-dialogs-temporal-validity-dialog-temporalvaliditydialog-optional-date-use-playhead)=

**Use playhead date** — Copy the current Timeline playhead date into this existence
boundary. World current time stays unchanged.

(help-inspect-src-gui-widgets-map-calibration-distance-dialog-calibrationdistancedialog-init-self-dist-input)=

**Measured distance** — Enter the real distance represented by the line measured on the
map.

(help-inspect-src-gui-widgets-map-calibration-distance-dialog-calibrationdistancedialog-init-self-unit-selector)=

**Distance unit** — Choose the unit for the measured real-world distance used to
calibrate the map.

(help-inspect-src-gui-widgets-map-calibration-distance-dialog-calibrationdistancedialog-init-self-btn-cancel)=

**Cancel** — Cancel this CalibrationDistance operation without accepting its pending
changes. This is separate from applying or saving them.

(help-inspect-src-gui-widgets-map-calibration-distance-dialog-calibrationdistancedialog-init-self-btn-ok)=

**Apply calibration** — Use the measured line and real distance to set this map's scale.

(help-inspect-src-gui-widgets-map-feature-actions-featureactionpresenter-show-layers-menu-menu)=

**Map settings menu** — Choose scale, hierarchy or detail-map footprint controls
for the selected map. Delete map is separated at the end. Opening or dismissing
the menu does not apply a change.

(help-inspect-src-gui-widgets-map-feature-actions-featureactionpresenter-show-canvas-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-header-self-temporal-count-button)=

**0 in date · 0 outside** — Show only vector features outside the current playhead date.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-header-self-btn-new-group)=

**New group** — New Group — Create a new layer group.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-header-self-btn-new-raster)=

**New raster** — New Raster — Create a new raster / heatmap layer.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-header-self-btn-delete)=

**Delete** — Remove the selected layer or feature after reviewing the available
confirmation. Deleting map content is separate from merely hiding it.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-feature-actions-row-self-btn-feature-actions)=

**Feature actions** — Show the selected feature's supported actions, such as editing
geometry, appearance or existence dates.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-tool-mode-buttons-btn)=

**Raster tool** — Choose the indicated raster editing tool. Changing tools is separate
from painting a cell.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-advanced-paint-toggle)=

**Advanced** — Show raw raster values for specialist workflows.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-display-value-spin)=

**Paint value in display units** — Set the continuous raster value to paint using the
layer's configured display scale.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-rgba-color-button)=

**Paint colour** — Choose the RGBA colour to paint on this colour raster layer.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-rgba-alpha-spin)=

**Paint alpha** — Set the opacity component of the RGBA paint colour.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-gradient-from-spin)=

**Gradient start value** — Set the starting value for a raster gradient.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-gradient-to-spin)=

**Gradient end value** — Set the ending value for a raster gradient.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-rgba-gradient-from-button)=

**Gradient start colour** — Choose the starting RGBA colour for a raster gradient.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-rgba-gradient-to-button)=

**Gradient end colour** — Choose the ending RGBA colour for a raster gradient.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-paint-value-selector-self-paint-value-spin)=

**Paint value spin** — Raw raster value to paint (0–65535) — drag to scrub, double-
click to type.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-entity-picker-self-entity-picker-combo)=

**Entity picker combo** — Shows the mapped class for the current paint value. Select a
class here to jump to its value, or type a value above to auto-highlight the matching
class.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-falloff-curve-combo-self-falloff-curve-combo)=

**Falloff curve combo** — Cosine: smooth S-curve (default) | Linear: uniform ramp |
Gaussian: tight centre, rapid falloff.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-gradient-sub-combo-self-gradient-sub-combo)=

**Gradient sub combo** — Select gradient style (only applies when Gradient tool is
active).

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-edit-action-row-self-btn-edit-toggle)=

**Paint** — Enter/exit raster edit mode — changes are applied to the active layer.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-edit-action-row-self-btn-palette)=

**Palette** — Palette — Open the colour map / class palette editor.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-edit-action-row-self-btn-stats)=

**Analyze** — Stats — Show coverage statistics for this raster layer.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-snapshot-row-self-btn-snapshot)=

**Create state** — Create Editable State — branch the displayed raster at the current
timeline date.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-snapshot-row-self-btn-edit-base)=

**Edit base** — Explicitly display and edit the undated base raster.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-snapshot-row-self-btn-edit-state)=

**Edit this state** — Select the dated raster state shown in the layer tree as the edit
target.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-layer-settings-self-blend-combo)=

**Blend combo** — How this layer blends with layers below it.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-layer-settings-self-btn-notes)=

**Notes** — Notes — Add or edit text notes for this raster layer.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-layer-settings-self-preset-combo)=

**Preset combo** — Apply a saved brush preset to the current layer.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-layer-settings-self-btn-query)=

**Query** — Query — Build a cross-layer spatial query.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-layer-settings-self-btn-clear-query)=

**Clear query** — Clear Query — Remove the spatial query overlay.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-make-button-btn)=

**Raster action** — Use this raster editing action in the current layer. The linked task
explains the raster working modes.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-make-labeled-spinbox-spin)=

**Raster tool amount** — Set the indicated raster tool amount within its displayed range
and units.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-make-slider-scrubber-row-spin)=

**Raster tool amount** — Set the indicated raster tool amount with the numeric control
or adjacent slider.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-jump)=

**Jump to raster state** — Move Viewing time to the selected raster state's date. World
current time remains unchanged.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-edit)=

**Edit raster state** — Choose the selected dated raster snapshot as the editing target.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-del)=

**Delete raster snapshot** — Remove this dated raster snapshot after confirmation. This
is separate from deleting the layer or its undated base.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-unlock)=

**Unlock layer** — Allow supported edits to this layer again. Unlocking does not change
its saved data by itself.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-toggle)=

**Layer visibility** — Show or hide this layer without deleting it or changing its
existence dates.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-rename)=

**Rename target** — Rename the selected map item. For a feature, this also
synchronizes its marker label and linked entry. Group names organize the map.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-properties)=

**Properties** — Edit the named group or map surface's visibility, opacity, notes
and zoom limits. Group settings affect all contents, including future additions.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-temporal-action)=

**Group visibility dates** — Restrict when the contents of this group are shown.
Feature dates still apply; group dates do not replace them.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-delete)=

**Delete layer** — Remove this layer or feature after confirmation. Hiding it instead
retains the saved map content.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-group)=

**New layer group** — Create a group for organizing related layers. Grouping does not
create a world relation.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-show-context-menu-action-raster)=

**New raster layer** — Create a raster layer with a chosen data mode, resolution and
initial data.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-populate-feature-layer-actions-properties)=

**Feature properties** — This former layer-properties route is now available as
Feature actions > Feature properties. It affects only the selected map feature.

(help-inspect-src-gui-widgets-map-map-layer-panel-maplayerpanel-populate-feature-layer-actions-rename)=

**Rename feature** — Synchronize the feature’s tree name, marker label and
linked entry name. Use Name in Layers in properties for a tree-only label.

(help-inspect-src-gui-widgets-map-map-scale-dialog-mapscaledialog-init-self-width-input)=

**Map width** — Set the physical width represented by the complete map image.

(help-inspect-src-gui-widgets-map-map-scale-dialog-mapscaledialog-init-self-unit-selector)=

**Map scale unit** — Choose the physical distance unit used for this map's scale.

(help-inspect-src-gui-widgets-map-map-scale-dialog-mapscaledialog-init-calibrate)=

**Calibrate from Measurement...** — Measure a known distance on the map to calculate its
total width.

(help-inspect-src-gui-widgets-map-map-scale-dialog-mapscaledialog-init-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-widgets-map-marker-size-dialog-markersizedialog-init-self-mode-selector)=

**Marker size behavior** — Choose map-scaled sizing or a fixed screen size. This affects
how the marker appears while zooming.

(help-inspect-src-gui-widgets-map-marker-size-dialog-markersizedialog-init-self-size-input)=

**Marker size** — Set the marker's size in the units appropriate to the selected sizing
behavior.

(help-inspect-src-gui-widgets-map-marker-size-dialog-markersizedialog-init-self-unit-selector)=

**Marker size unit** — Choose the measurement unit for the marker's size.

(help-inspect-src-gui-widgets-map-marker-size-dialog-markersizedialog-init-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-self-name-edit)=

**Raster layer name** — Name this raster layer for identification in Layers.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-self-mode-combo)=

**Raster data mode** — Choose discrete classes, continuous values or RGBA colours. The
mode determines painting and palette controls.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-self-res-combo)=

**Raster resolution** — Choose the new raster's pixel dimensions. Resolution determines
the amount of editable raster detail.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-self-default-spin)=

**Default value:** — Initial value for all pixels (0–65535).

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-self-browse-btn)=

**Browse…** — Import an existing image as the raster layer data.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-self-clear-btn)=

**Clear image source** — Remove the selected raster import image from this draft. The
source image file is retained.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-init-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-build-value-range-group-self-display-min-edit)=

**Display minimum** — Set the real-world display value corresponding to the low end of
the raw raster range.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-build-value-range-group-self-display-max-edit)=

**Display maximum** — Set the real-world display value corresponding to the high end of
the raw raster range.

(help-inspect-src-gui-widgets-map-raster-layer-dialog-rasterlayerdialog-build-value-range-group-self-display-unit-edit)=

**Display unit** — Name the unit shown for mapped raster values, such as degrees or
metres.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-ui-btn-box)=

**Box** — Review the dialog’s choices, then use its acceptance or cancellation action.
Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-discrete-ui-btn-auto-color)=

**🎨 Auto-color** — Assign a qualitative colour palette to each row in sequence.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-discrete-ui-btn-export)=

**Export palette** — Save this raster colour map or class palette for reuse. This does
not export the raster's painted cells.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-discrete-ui-btn-import)=

**Import palette** — Load a colour map or class palette for this raster. Review its
entries before accepting it.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-discrete-ui-self-table)=

**Raster classes** — Edit each class's raw value, colour, label and optional world-entry
mapping.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-discrete-ui-btn-add)=

**Add palette entry** — Add a discrete raster class with its value, colour and optional
linked entry.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-preset-combo)=

**Gradient preset** — Choose a preset colour gradient for continuous raster display.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-add-stop-btn)=

**+ Add stop** — Add a new colour stop to the gradient.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-stretch-min-spin)=

**Stretch min spin** — Minimum value mapped to the start colour — drag to scrub.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-stretch-max-spin)=

**Stretch max spin** — Maximum value mapped to the end colour — drag to scrub.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-btn-auto-stretch)=

**Auto-stretch** — Set stretch range from actual data range.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-btn-reset-stretch)=

**Reset** — Reset stretch to full 0–65535 range.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-display-mapping-enabled)=

**Map raw values to real-world units** — Display values in the legend and probe popup
using a real-world scale (e.g. 0–65535 → -10–40 °C).

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-display-min-edit)=

**Display minimum** — Set the real-world value corresponding to the raw raster range's
low end.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-display-max-edit)=

**Display maximum** — Set the real-world value corresponding to the raw raster range's
high end.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-display-unit-edit)=

**Display unit** — Name the unit used in this raster's legend and probe values.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-display-format-edit)=

**{:.2f}** — Python format string applied to each display value, e.g. {:.1f} or {:.0f}.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-display-scale-combo)=

**Display scale** — Choose how raw raster values map to the configured display range.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-linked-item-controls-self-linked-type-combo)=

**Linked entry type** — Choose whether the palette's linked world entry is an Entity or
Event.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-linked-item-controls-self-linked-name-edit)=

**Linked name edit** — Link this colour map to a world entity or event by name.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-stop-row-pos-spin)=

**Pos spin** — Stop position along the gradient (0 = start, 100 = end) — drag to scrub.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-stop-row-color-btn)=

**Gradient stop colour** — Choose the colour at this gradient stop. Intervening colours
are calculated between stops.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-stop-row-del-btn)=

**Remove gradient stop** — Remove this colour stop from the gradient draft.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-entry-row-spin)=

**Spin** — Raster pixel value for this class — drag to scrub, double-click to type.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-entry-row-btn)=

**Class colour** — Choose the display colour for this discrete raster class.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-entry-row-label-edit)=

**Class label** — Name this raster class for the palette and legend.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-entry-row-type-combo)=

**Class entry type** — Choose whether this class maps to an Entity or Event.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-entry-row-entity-name-edit)=

**Class world entry** — Choose the world entry represented by this raster class. The
class value remains a raster value, separate from its name.

(help-inspect-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-add-entry-row-remove-btn)=

**Remove palette entry** — Remove this class mapping from the palette draft. This does
not erase painted raster cells.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-content-self-btn-confirm-map-edit)=

**Confirm** — Confirm the active marker, drawing or geometry working copy. The banner
identifies the operation being saved.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-content-self-btn-cancel-map-edit)=

**Cancel** — Discard the active map-tool working copy and keep the saved feature. This
does not delete the underlying Event or Entity.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-status-row-self-temporal-outside-button)=

**0 features outside this date** — Filter the Layers panel to features outside the
current date.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-inspector-control-self-open-inspector-action)=

**Open in inspector** — Deliberately open the selected map feature’s linked Event or
Entity. Ordinary map selection can remain local instead.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-feature-actions-control-self-feature-actions-menu)=

**Feature actions** — Review operations available for the selected map feature.
Inspection explains each action without activating it.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-feature-actions-control-self-feature-actions-action)=

**Feature actions** — Open the selected feature's editing, appearance, history and
visibility actions.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-breadcrumb-self-btn-parent)=

**Parent map** — Navigate from this detail map to its parent map, using the existing
unfinished-map-edit safeguards.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-delete-trajectory-keyframe)=

**Delete journey point** — Remove the selected point from the journey working copy.
Apply the journey separately to save the change.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-add-trajectory-location)=

**Add Location** — Add a dated location at the current playhead.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-accept-second-trajectory-location)=

**Accept Second Location** — Add the destination marker at the current later playhead
date.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-reload-trajectory)=

**Discard and reload journey** — Reload the saved journey into the working copy,
discarding local changes while keeping the journey editor open.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-apply-trajectory)=

**Apply** — Save the complete journey working copy as one undoable change. Accepting an
individual location or timing preview does not save the whole journey.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-cancel-trajectory)=

**Cancel** — Discard the journey working copy and keep the saved track. Cancelling does
not move the Timeline back.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-feature-geometry-edit-strip-self-btn-geometry-discard-reload)=

**Discard and reload geometry** — Reload saved geometry into the current working copy,
discarding local changes without deleting the feature.

(help-inspect-map-smooth-path)=

**Smooth Path** rounds corners in the working copy with editable points.
Each pass keeps the start and end points in place.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-segment-panel-self-trajectory-arrival-mode)=

**Trajectory arrival mode** — Choose how this location is reached from the previous one:
Travel follows the route; Relocation switches at the arrival date without implying a
travelled path.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-trajectory-date-previous)=

**One day earlier** — Move the selected journey point's draft date one lore day earlier.
The whole journey still requires Apply to save.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-trajectory-date-next)=

**One day later** — Move the selected journey point's draft date one lore day later. The
whole journey still requires Apply to save.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-shift-trajectory-later)=

**Shift Later** — Apply this date change to all later locations.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-edit-trajectory-date)=

**Edit journey date** — Open date editing for this journey point. Changes remain within
the journey working copy until Apply.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-trajectory-date-use-playhead)=

**Use Playhead** — Set this keyframe's date to the current timeline playhead.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-finish-trajectory-date)=

**Finish point date** — Accept the edited point date into the journey working copy. This
does not save the complete journey yet.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-cancel-trajectory-date)=

**Cancel Date** — Restore the point’s date from before this date edit. The journey
session stays open and the Timeline stays where it is.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-make-trajectory-route-point)=

**Make Route Point** — Calculate this point's date automatically from its travel leg.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-make-trajectory-timed-location)=

**Make Timed Location** — Keep this point's calculated date as an independently editable
date.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-set-trajectory-speed-anchor)=

**Set Start Anchor** — Keep this keyframe fixed as the start of a speed-equalization
range.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-equalize-trajectory-speed)=

**Equalize Speed to Here** — Preview constant speed between the fixed start and this
keyframe.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-make-intermediate-automatic)=

**Make Intermediate Automatic** — Keep the timed endpoints and calculate every point
between them.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-equalize-whole-trajectory)=

**Equalize Whole** — Preview constant speed between the trajectory endpoints.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-clear-trajectory-speed-anchor)=

**Clear Anchor** — Remove the selected speed start anchor without changing dates.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-apply-speed-equalization)=

**Apply Equalization** — Accept this timing preview into the journey working copy. Use
the journey’s Apply action separately to save the complete track.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-cancel-speed-equalization)=

**Cancel Equalization** — Restore the working dates from before this preview.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-map-selector)=

**Map selector** — Switch between maps in this world.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-btn-new-map)=

**New Map** — Create a new map in this world.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-btn-map-overflow)=

**Map settings** — The former Map actions entries now share the Map settings
menu with scale and distance calibration. Feature and group properties remain
separate.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-viewport-controls-self-btn-fit-view)=

**Fit to View** — Zoom and pan to fit all content in view.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-viewport-controls-self-btn-settings)=

**Map settings** — Configure the selected map's scale, hierarchy and detail-map
footprints. Delete map remains a separate, confirmed action at the end of the menu.

(help-inspect-map-settings-scale)=

**Scale and distance calibration** — Open the existing map-scale dialog. Set a
known map width or choose measurement-based calibration; confirm to save or
cancel to leave the proposed width unchanged.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-add-marker)=

**Add Marker** — Add a marker to the map (click the map to choose its position).

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-draw-path)=

**Draw Path** — Draw a polyline path (click vertices, then Confirm or press Enter).

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-draw-region)=

**Draw Region** — Draw a polygon region (click vertices, then Confirm or press Enter).

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-snap)=

**Snap** — Enable snapping while placing or editing map geometry. This helps align
points. Kraken restores your Snap setting when you restart.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-legend-toggle)=

**Legend** — Show / hide the raster layer legend overlay.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-temporal-ghosts)=

**Temporal Ghosts** — Show outside-time features as faint authoring ghosts. This
session-only view does not change their existence dates or bypass manual hiding.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-mode-controls-self-btn-edit-trajectory)=

**Edit Trajectory** — Edit this entity's trajectory directly on the map.

(help-inspect-src-gui-widgets-map-widget-mapwidget-build-mode-controls-self-mode-indicator)=

**● Normal** — Current editing mode — click to exit.

(help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-master-action)=

**Manage Map Hierarchy…** — Browse independent roots and descendants, then
choose attachment, detachment, placement editing or navigation. Opening the dialog
does not change saved relationships.

(help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-register-action)=

**Attach or change parent…** — Choose a valid parent. With **Keep geographic
placement** selected, **Change parent** saves the relationship and preserved
placement immediately. For manual placement, **Place on parent map** opens an
unsaved preview. **Apply** saves the relationship and placement together, and
**Cancel** leaves the saved hierarchy unchanged.

(help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-show-footprints-action)=

**Show Footprints** — Show or hide saved detail-map footprints on parent maps.
Kraken remembers this choice on this installation.

(help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-edit-footprint-action)=

**Edit detail footprint** — Edit the detail map's footprint on its parent map using a
map working copy.

(help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-delete-action)=

**Delete map** — Delete this map after confirmation. Review the scope carefully; hiding
a layer is a separate operation.

(help-inspect-src-gui-dialogs-icon-picker-dialog-projecticoncard-show-context-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-dialogs-icon-picker-dialog-projecticoncard-show-context-menu-edit)=

**Edit Icon…** — Edit the name, category, size and anchor.

(help-inspect-src-gui-dialogs-icon-picker-dialog-projecticoncard-show-context-menu-delete)=

**Delete Icon…** — Remove an unused icon; restore it with Undo.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-trajectory-context-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-trajectory-context-menu-edit-action)=

**Edit trajectory** — Open the selected Entity marker's journey working copy. Apply
saves the complete track; Cancel discards the working copy.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-menu)=

**Menu** — Open the Menu menu to choose a related operation. Opening the menu does not
apply any of its actions.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-add-action)=

**Add marker here** — Start placing a marker at this map location, then choose the Event
or Entity it represents.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-draw-path-action)=

**Draw path here** — Start drawing a path from this map location. Confirm saves the
drawing; Cancel discards it.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-draw-region-action)=

**Draw region here** — Start drawing a region from this map location. Confirm saves the
drawing; Cancel discards it.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-border-strength-dialog-spin)=

**Border Width (px):** — Set border width (px) for this view, using the units and
allowed range shown beside the field.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-border-strength-dialog-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-stroke-btn)=

**Stroke Color:** — Choose a display colour for this style. Styling does not create or
remove a world relation.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-line-style-combo)=

**Line style** — Choose a solid or dashed outline for this path or region. This changes
global appearance rather than historical vertices.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-fill-btn)=

**Fill Color:** — Choose a display colour for this style. Styling does not create or
remove a world relation.

(help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-buttons)=

**Buttons** — Review the dialog’s choices, then use its acceptance or cancellation
action. Inspecting a button never accepts or rejects the dialog.

(help-inspect-src-gui-widgets-map-raster-stats-panel-rasterstatspanel-init-close-btn)=

**Close raster statistics** — Close the raster coverage statistics view.

(help-inspect-src-gui-widgets-map-raster-stats-panel-rasterstatspanel-build-discrete-view-table)=

**Raster coverage** — Read per-class coverage statistics for this raster layer. This is
a read-only analysis of existing raster data.

(help-inspect-feature-lock)=

Lock the feature against ordinary map interaction without changing its geometry or
existence dates.

(help-inspect-feature-unlock)=

Unlock the feature so its supported editing actions can be used again.

(help-inspect-feature-jump)=

Move Viewing time to a date when this feature is present. World current time stays
unchanged. This action is unavailable when no definitely valid date is known,
including empty inherited windows. Inspect Visibility dates to resolve the cause.

(help-inspect-feature-validity)=

Edit Exists from and Exists until independently of the feature’s geometry.

(help-inspect-feature-layers)=

Reveal the selected feature in Layers without changing its saved content.

(help-inspect-feature-geometry)=

Prepare a working copy of the border or path at the viewed date. Confirm saves it;
Cancel discards it.

(help-inspect-feature-base-geometry)=

Prepare a working copy of the undated Base Geometry, whatever date you are viewing.
Confirm saves it; Cancel discards it.

(help-inspect-feature-style)=

Edit the path or region’s global appearance. This does not change historical vertices or
existence dates.

(help-inspect-feature-history)=

Manage Base Geometry and dated geometry states, including their dates and deletion.

(help-inspect-feature-appearance)=

Edit the marker’s size and artwork anchor in a working copy. Confirm saves the
appearance; Cancel restores it.

(help-inspect-feature-icon)=

Choose a library or imported icon for the marker without moving it or changing its
linked entry.

(help-inspect-feature-journey)=

Create or edit the Entity marker’s dated journey. Apply saves the complete track;
individual point edits remain a working copy until then.

(help-inspect-feature-copy)=

Copy the selected marker’s appearance without copying its location, layer, linked entry
or timeline validity.

(help-inspect-feature-paste)=

Paste the copied appearance onto this marker. Its location, layer, linked entry and
timeline validity remain unchanged.

(help-inspect-feature-anchor)=

Reset the artwork attachment to the icon’s centre without changing the feature’s saved
map coordinate.

(help-inspect-feature-size)=

Choose map-scaled or fixed-on-screen marker sizing and its size units.

(help-inspect-feature-reset-size)=

Restore this library icon’s default marker size without changing its linked entry or
location.

(help-inspect-feature-border)=

Set the vector marker’s border strength. This changes appearance rather than historical
border vertices.

(help-inspect-feature-fill)=

Choose the vector marker fill colour without changing its location or identity.

(help-inspect-feature-border-color)=

Choose the vector marker outline colour without changing its geometry.

(help-inspect-feature-no-fill)=

Make the vector marker fill transparent while retaining its outline and location.

(help-inspect-feature-no-border)=

Remove the vector marker outline while retaining its fill and location.

(help-inspect-empty-mapwidget-build-map-content-351)=

Create a map from an image, then name it. Creating a map does not automatically place
Events or Entities on it.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-tree-view-self-tree)=

**Layers tree** — Select and organize map layers, groups, features and dated raster
states. Visibility and locking are separate from deletion.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-opacity-bar-self-opacity-slider)=

**Target opacity** — Change the named feature, group or map surface's local
opacity. Group opacity multiplies descendant values. Locked features must be
unlocked before changing this control.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-mode-specific-paint-controls-self-fill-tolerance-slider)=

**Fill tolerance** — Set how similar raster values must be for the fill tool to include
them.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-paint-value-selector-self-swatch-grid)=

**Class paint value** — Choose the discrete raster class to paint. Selecting a swatch
does not paint a cell.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-build-paint-value-selector-self-gradient-scrubber)=

**Continuous paint value** — Choose a continuous raster paint value from the displayed
gradient. Choosing a value is separate from painting the map.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-make-slider-scrubber-row-slider)=

**Raster tool amount** — Adjust the indicated raster tool amount using the slider or
adjacent numeric control.

(help-inspect-view-src-gui-widgets-map-map-layer-panel-maplayerpanel-make-labeled-slider-slider)=

**Raster tool percentage** — Adjust the indicated raster tool percentage within its
displayed range.

(help-inspect-view-src-gui-widgets-map-raster-palette-editor-rasterpaletteeditor-build-gradient-ui-self-stretch-scrubber)=

**Gradient stretch** — Adjust the range mapped to the continuous raster palette's
gradient colours. This changes display mapping rather than painted values.

(help-inspect-view-src-gui-widgets-map-widget-mapwidget-init-self-view)=

**View** — Inspect and navigate the map canvas. Active tools can place or edit features;
inspection explains the canvas without selecting, moving or confirming a feature.


(help-inspect-map-stroke-width)=

**Stroke width** — Set the global outline width of this path or region in pixels. This changes appearance rather than historical vertices.

(help-inspect-map-stroke-decrease)=

**Decrease stroke width** — Reduce this path or region outline by one width step. This does not change its geometry.

(help-inspect-map-stroke-increase)=

**Increase stroke width** — Increase this path or region outline by one width step. This does not change its geometry.

(help-inspect-appearance-hex-colour)=

**Hex colour** — Enter the colour as a hexadecimal RGB value. The preview shows the proposed colour before confirmation.

(help-inspect-appearance-accept-colour)=

**Use colour** — Confirm this colour choice and close the picker. The requesting style control determines which appearance is changed.

(help-inspect-raster-fill)=

**Raster fill** — Fill a contiguous raster region with the selected value or colour. Tolerance controls which neighbouring values are included.

(help-inspect-raster-gradient)=

**Raster gradient** — Paint a transition between the configured start and end values or colours using the selected gradient shape.

(help-inspect-raster-sample)=

**Raster sample** — Read a raster cell to choose its value for painting. Sampling does not repaint the cell and is unavailable for RGBA layers.

(help-inspect-raster-hardness)=

**Brush hardness** — Set brush edge hardness: zero gives a soft edge and 100 gives a hard edge.

(help-inspect-raster-brush-opacity)=

**Brush opacity** — Set brush strength: 100 fully replaces the affected value, while zero makes no change.

(help-inspect-raster-brush)=

**Raster brush** — Paint raster cells with the selected value or colour. Brush size, hardness and opacity control its effect.

(help-inspect-feature-properties)=

**Feature properties** — Change only the selected map feature. Review its name, containing group path and inherited restrictions before accepting. Group settings continue to apply.

(help-inspect-map-scope-properties)=

**Target properties** — Edit the named group, raster layer or base map. A group affects all descendants and items added later; a map surface affects only itself.

(help-inspect-map-group-dates)=

**Group visibility dates** — Restrict the dates on which this group’s features are shown. Feature dates combine with these bounds rather than being replaced. Raster and base map dates are unaffected.

(help-inspect-map-hierarchy-independent)=

**Make independent** — Detach the selected map from its parent while retaining its
own descendants and local content. Undo restores its previous relationship.

(help-inspect-map-hierarchy-tree)=

**Map hierarchy** — Select a map to attach, change parent, make independent, edit
placement or navigate. Independent roots are separate until explicitly registered.
A diagnostic tooltip identifies inconsistent legacy metadata without repairing it.

(help-inspect-map-placement-controls)=

**Placement controls** — Adjust an unsaved placement on its parent map.
**Reset rotation** sets its rotation to zero; **Zoom to footprint** fits the preview
in the viewport. Neither saves a relationship. Opacity and comparison locking
are temporary aids. Use the map's **Apply** or **Cancel** actions to finish.

(help-inspect-map-placement-opacity)=

**Image opacity** — Adjust only the preview image transparency to compare landmarks.
This does not change the registration, map image, raster layers or saved opacity.

(help-inspect-map-placement-lock)=

**Lock placement while comparing** — Temporarily prevent dragging, nudging and
rotation while comparing images. Unlock to adjust again. Apply and Cancel remain
available; locking does not save or permanently lock the map.

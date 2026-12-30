(help-local-ai-access)=

# Discuss your world with a local AI connector

Use **Settings Center → Kraken → Integrations** to let AI assistants on this
computer read your worlds and, if you allow it, change them. Everything starts
off. You need no Kraken API key, cloud account or local model. Your assistant has
its own account and availability requirements.

You set permissions once. They apply to every assistant you connect, in every
world, until you change them. An assistant cannot ask Kraken for more access.

## Connect an assistant

1. In **Settings Center → Kraken → Integrations**, find **Connect an assistant**.
   Select **Codex** or **Claude Desktop**, then choose **Connect Codex** or
   **Connect Claude Desktop**. Check the destination and choose **Save**.
   This updates the client file immediately. Restart the client.
   For other clients, use the manual examples below.
2. Turn on **Let AI assistants use Kraken**.
3. Select what assistants can read and change.
4. Open a world. The page shows **On** and the world's name. The status bar shows
   **AI access on**.
5. In your assistant, ask it to identify the shared world, then retrieve a known
   Entity or Event. Check the returned record IDs and dates against Kraken.

## Check a connection

Under **Connect an assistant**, select the client to inspect its saved configuration.
Open **Connection details**. **Refresh configuration and activity** reads the
file again and displays calls Kraken has seen since
AI access last started. It does not launch a test client. Ask the assistant to check
Kraken capabilities to produce a fresh observation.

Activity covers all clients. Use **Connection details** to compare the session
code with the one returned to your assistant. An unidentified call cannot be
assigned to a named client. Two minutes without a call marks the observation
inactive. This does not change permissions.

If Kraken has no active session, open a world and turn on AI access first.
If the assistant reports an unidentified connection, check the selected
configuration, upgrade a legacy profile and restart the **client application**
once. Restarting Kraken alone does not reload the client configuration.

If the assistant is identified but cannot call a tool, compare its available
tools with the server list from `get_capabilities`. Refresh the host's tool list
or check its tool restrictions. A host may cache or filter tools.

## Choose what assistants can change

Under **What assistants can change**, select any of these:

- **Create records** adds Entities, Events and relationships.
- **Modify records** changes existing ones.
- **Import images** attaches pictures to Entities and Events.

Then choose how changes are applied:

- **Apply changes directly** saves them at once. Kraken does not ask again. Your
  assistant may have its own prompts. Undo reverses a whole batch.
- **Hold changes for my review** collects them as proposals on this page. Edit
  fields or remove operations, save the revision and check timing consequences
  before applying. Rejecting removes the proposal from the list. Earlier revisions
  remain in the world database. You can review proposals while AI access is off.

Changes on this page apply immediately, also to assistants that are already
connected. If you withdraw a permission, unfinished work that relied on it is
discarded.

If an assistant tries something you have not allowed, Kraken refuses and tells it
to point you to this page.

Only an assistant that Kraken can identify may change a world. If the page shows an
older read-only connector, choose **Upgrade configuration**. Older profiles keep
their identity. If the names differ, **Resolve configuration** replaces the launch
name with the environment name after confirmation. **Copy connector configuration**
copies just the launch entry for the current setup, excluding credentials and
unrelated settings. Kraken leaves unfamiliar commands and unreadable files alone.

For manual setup, append `"--profile", "writing-desk"` to the launch arguments,
after the launcher script for a source installation. The existing
`KRAKEN_MCP_PROFILE` environment variable also works. If both are set, the
names must match. Use 1–48 letters (A–Z or a–z), digits, underscores or hyphens.
Use a different profile for each client. The connector keeps its profile
credential in your operating system's keyring. Omit both profile settings for anonymous read-only access. A profile identifies a client across restarts.

Save or resolve conflicting local drafts first. If records changed, reread them
and prepare a fresh change. After a lost response, use the same profile and
request key to check status before retrying. The connector can recover a brief
interruption for up to 30 seconds in the same authenticated session.
A proposal is never proof that the world changed. Undo preserves the original
receipt, so retrying the same request will not reapply an undone edit.

### Attach images to Entities and Events

With **Import images** selected, your assistant can stage and attach generated
artwork without a Kraken prompt. This permission does not share saved image
previews.

The assistant can check for `media` in `get_capabilities` → `authoring.groups`.
**Import images** alone can add images to existing records. Also select **Create
records** to create the owner in the same batch. When changes are held for review,
open **Review proposals**, check the target and preview, edit the caption or remove
an image, then save revisions before applying. **Discard unsaved edits** restores
the saved proposal. Undo reverses the batch. Redo uses Kraken's copy.

The assistant hands pictures to Kraken through a folder on this computer:

1. Under **Image folder (optional)**, select **Choose folder**. Pick the smallest
   local folder containing your assistant workspaces, for example
   `Documents\Codex`. Avoid synced folders and shared repositories. Anyone with
   access to the folder may see the temporary images.
2. Ask the assistant to verify its workspace and attach the artwork. It writes a
   short test file in `.kraken-inbox` before copying a PNG, JPEG or WebP into a
   reserved file. A new workspace under the same folder needs a fresh test file.

The assistant needs a saved file. A picture that it generates, or that you paste
or attach to the chat, may reach it only as something to look at. Save the picture
yourself, then choose it in Kraken's picker as described below or give the
assistant its full path. Do not ask the assistant to extract or save the data of a
picture shown in the chat. That can fill the conversation and end it.

The assistant can also hand over a map background. It must be a static PNG, JPEG
or WebP image without a camera rotation tag. Kraken keeps it unchanged. See
[Let an assistant change maps](#let-an-assistant-change-maps).

Kraken uses this folder for every assistant and world. If verification stalls, ask
the assistant to try again. If you moved or replaced the folder, choose it again.
**Forget folder** stops new transfers through it.
Already staged images and saved attachments remain available within their
usual limits. The assistant may have its own rules for generating or copying
files.

For a picture without a file, or if the client cannot copy files, save the
picture on this computer and ask the client to call `request_image_selection`.
For a map background, the client must ask for one. The window title then says so,
and Kraken keeps the file unchanged, including any details stored inside it.
Select the images in Kraken. The picker does not send your original paths to the
assistant. The assistant waits up to 40 seconds for your choice. If it stops
waiting, write to it after picking.

Poll `get_image_import_status` until ready. For each image use `attach_image`
in a changeset with its `staged_image_id`, optional caption, and an owner
with kind and ID. Supply the owner's `gallery_revision` from
`get_authoring_baseline` as `expected_revision`. For an earlier create
operation use kind and `temp_id` instead and omit the revision. Refresh stale
gallery baselines before making a new proposal. Reading existing captions or
previews still needs the matching choices under **What assistants can read**.

Static images only, up to 32 MiB and 64 million pixels each. A batch accepts
up to ten images. Staging and pending proposals share a 256 MiB budget per
client. Use `discard_staged_image` with the import ID to discard unused images.
Unused reservations expire in an hour or when access ends. Submitted proposals
remain in the world until resolved and are excluded from portable exports.
Only accepted images and thumbnails travel with the exported world.

## Test local generation prompts

This optional development workflow needs a configured LM Studio server on this
computer. It sends selected prompts and generated responses to the connected
assistant for evaluation. It does not save descriptions or change task templates.

1. Under **Developer experiments**, select **Run local generation experiments**.
   The choice stays on until you clear it.
2. Check that the page shows **On** and the world's name.
3. Ask your assistant to prepare an experiment for a saved Entity or Event and a
   specific writing task. Unsaved editor drafts are excluded. For a date-scoped
   Entity context, supply the viewing date; map context also requires map sharing.
4. Ask it to run the baseline, inspect the result, and compare temporary variants.
   Variants can change instructions, headings and section order, while the factual
   blocks and original task remain unchanged. The assistant polls experiment and
   trial identifiers until preparation or generation completes.
5. Review the assistant's evidence and recommendations before making a separate
   development change to Kraken's prompts.

There are no run or experiment-count quotas. One experiment job runs at a time.
Preparation does not generate text. Results remain in memory. Turning AI access
off, withdrawing a read choice, changing the world, restoring a backup or closing
Kraken removes them and cancels active work.
An assistant can also cancel an individual experiment. Cancellation may take time
to reach the local server; completed content already sent to an assistant cannot
be recalled.

Saved lore edits leave an already prepared experiment's facts frozen at its
reported revision. Prepare a new experiment to test newer facts. Edits during
preparation cause preparation to fail instead of mixing revisions. A failed local
model request does not fall back to a cloud model. Retrieval uses local embeddings;
cached sentence-transformer models are loaded without downloads.

For a dated Entity comparison, prepare with `include_retrieved`,
`include_undated` and `freeze_relationships` enabled. The baseline uses
reference prose. If retrieval returned hits, set the trial variant's
`relationships` to `none`, `legacy` or `qualified`. These choices reuse the
same hits and viewing day. Legacy statements can include expired or future
relationships. Use them only as an experimental control. To omit the entire
retrieved block, exclude `retrieved` without setting `relationships`.

To compare grounding choices, set `grounding_variant` when preparing a new
experiment. Keep the task, selected record, viewing day and model unchanged.
The letters apply only to this experiment.

| Choice | What changes |
| --- | --- |
| A (default) | Current generation instructions and evidence |
| B | Adds factual and uncertainty rules tailored to the operation |
| C | Includes saved classifications and spells out Event order |
| D | Removes duplicate evidence and prioritizes requested facts under limits |
| E | Combines B, C and D |
| F | Adds larger evidence and automatic output allowances to E |
| G | Adds guidance for interpreting classifications, ended intervals and Event order to F |

For F or G, load the selected model in local LM Studio before preparing
the experiment. Kraken checks the loaded instance's context length. You can
supply `model_context_window` in tokens to test a smaller window or to specify
the active length when discovery is unavailable. Use the loaded value, not
the model's advertised maximum. A trial that would exceed the estimated window
requires a smaller output allowance or fewer evidence blocks. A remains the
MCP control. The desktop selects G automatically on eligible local models.

Custom tasks retain your instructions and persona. Experimental ranking cannot
restore facts excluded by the viewing day. An omitted fact does not prove a
relationship ended. Use History to playhead when asking about a past interval.
Preparation diagnostics show evidence counts and approximate section sizes.
The separate relationship comparison above remains opt-in.

Each session can retain 32 MiB of evidence. Large results are returned in text
pages; assistants must follow `next_offset` to read the complete JSON. Experiment
content is not
automatically written to the AI audit log.

The default shares the current world's saved Entity/Event facts, calendar rules
and relationship inventory. Time-context reads also observe world Now and the live
playhead. **What assistants can read** adds Longform structure, map
facts, attachment captions, image previews and local semantic search. Unsaved
drafts, arbitrary file browsing, credentials and other registered worlds remain
excluded. Changes need the choices under **What assistants can change**.
Whole-world sharing can include sensitive information you wrote into ordinary
prose; Kraken cannot recognize every secret in authored text.

The endpoint is local to your computer. The assistant may send returned excerpts
to its AI provider. This is not an offline AI processing guarantee. Configured
clients under your operating-system account share the same authorization; this
does not defend against malicious software already running as that user.

## Let an assistant change maps

**Change maps** under **What assistants can change** is off by default. To use it,
also select **Maps** under **What assistants can read**, and **Create records**,
**Modify records** or both. A new map also needs **Import images**.

**Change maps** covers changes that name a map. A dated border or path that
follows an Event moves when the Event's date changes, and **Modify records** is
enough for that. Without **Maps** read access, the assistant is told that maps are
affected but not which ones. Your review in Kraken still shows them.

An assistant can then:

- Create a map from an image, and create, rename, move and adjust layers.
- Place an Entity or Event as a marker, path or region. Each has one place per map.
- Correct a label, position, shape or marker icon.
- Give a path or region a new shape from a date on, or from the start or end of an
  Event. It can also correct or remove such a dated shape.

Assistants give every position and shape as coordinates from 0 to 1, as fractions
of the map image's width and height. They cannot give positions in pixels.

It cannot delete maps, layers or features, replace a map's background, unlock a
layer, change trajectories or see icon files. It also does not read or change how
detail maps are registered to a parent map.

One request is limited to 128 KiB, which holds an outline of about 3,400 points.
Draw or edit a larger outline in Kraken. A request has ten seconds. A region with
500 holes took between 7 and 12 seconds to save, and one with 100 holes took less
than half a second.

In tests on one Windows computer, opening a map paused Kraken for about half a
second with 100 features, 9 seconds with 500 and 40 seconds with 1,000. Once a
map was open, moving the playhead took less than a fifth of a second with up to
1,000 features. Placing the labels afterwards took about 0.3 seconds with 1,000.
10,000 dated shapes on 100 features caused no pause longer than a fifth of a
second, and 50,000 paused for a quarter of a second.

One request is one step in Kraken's history, so a single **Undo** reverses all of
it. Finish or cancel your own map edit first: Kraken refuses a change to a map that
you are editing or painting.

### Review a proposed map change

With **Hold changes for my review**, open **Review proposals**. Kraken shows each
map change as a picture:

- **Before** and **After** appear side by side, or one below the other in a narrow
  window. The dashed line is the old shape.
- The heading tells you if it is a **Correction from the start**, a **Dated change**
  or another kind of change. The text names the map, the feature and the date.
- **After** is the shape that Kraken will save. Kraken says if it combined
  overlapping parts.
- **Show whole map** shows the place on the map. **Enlarge comparison** opens a
  larger view.

Kraken checks everything again when you apply the proposal. If something it depends
on has changed, nothing is applied, and you can ask for a new proposal. If you turn
off a permission that it needs, the proposal stays but cannot be applied until you
turn the permission on again.

If moving an Event would give two shapes of a border the same second, the Event
still moves. The border keeps its date, and the review says so.

## Client setup reference

For Claude Desktop, add this entry to its local MCP server configuration using
the client's supported configuration workflow, then restart the client:

```json
{
  "mcpServers": {
    "projektkraken": {
      "command": "C:\\Apps\\Kraken\\KrakenMCP.exe",
      "args": []
    }
  }
}
```

For Codex, add the equivalent entry to its MCP configuration:

```toml
[mcp_servers.projektkraken]
command = 'C:\Apps\Kraken\KrakenMCP.exe'
args = []
```

No credential belongs in either configuration. The connector discovers each
active Kraken session through protected local storage.

Maintainers can generate a Claude desktop extension and a ChatGPT desktop-only
plugin from a built Windows package with `python -m scripts.package_mcp_clients`.
These packages launch the same connector. ChatGPT support is unverified until
the installed plugin successfully calls a tool in a locally executing Desktop
chat. Public local-plugin distribution may require OpenAI approval; installation
does not make the connector available to web or mobile chats. No public server
or tunnel is provided.

Source-checkout users can configure the checkout's Python executable with
`-m src.integrations.mcp.connector`, using the repository root as the working
directory. Packaged users do not need Python or Node installed.
Use the same Python environment for a source host and its connector. Microsoft
Store Python can redirect application-data storage; mixing that source host with
the frozen connector can make the active session undiscoverable.

## Stop and recover

(help-mcp-stop)=

Choose **AI access on → Turn off AI access** in the status bar, or clear **Let AI
assistants use Kraken** in Integrations. Kraken revokes the credential first,
discards unfinished results and closes the endpoint. Already returned content
cannot be retracted. Settings Apply/Cancel does not control these immediate
actions. Your other choices are kept for the next time you turn AI access on.

AI access stays on until you turn it off. It resumes after you restart Kraken,
change worlds or restore a database. An assistant must start a new investigation
after a world change.

If access cannot start, another Kraken window may be using it. Turn AI access off
there. Only one session can be published per user, and Kraken keeps trying. If the
assistant reports **UNAVAILABLE**, confirm that Kraken shows **On**; never fix this by adding
credentials to the chat or exposing the endpoint to the internet.

## Results and limits

Event context keeps definite overlaps in `concurrent_events`.
`possible_overlap_events` and `uncertain_order_events` carry separate
qualifications in both full and compact responses. Use the timing evidence
and `reference_label` when `reference_exact` is false. A layout coordinate
alone cannot establish an exact date. Omission counts refer to the bounded
snapshot.

### Available reads

| Tool | Returned information |
| --- | --- |
| `get_active_world` | Identity and name of the explicitly shared world. |
| `get_world_overview` | Saved Entity/Event totals, revision-bound saved relationship counts and endpoint-kind breakdown, plus active-calendar metadata. |
| `list_calendars`, `read_calendar_section` | Saved calendar identities and exact month, week, leap-rule and year-variant definitions, with bounded continuation. |
| `get_time_context` | Saved world Now, displayed Now, observed live playhead, calendar identity, view version and a separate system UTC clock. |
| `browse_relationships` | World-wide saved edge identities and predicates, including Event→Event and unresolved endpoints; excludes attribute bodies and date filtering. |
| `search_world` | Matching names and description excerpts around literal matches. |
| `browse_world` | Saved objects filtered by kind, type, tags or an Event date range, with description excerpts and Event timing. |
| `get_object` | Full saved description, public attributes, tags, timestamps, source identity and Event timing. |
| `get_objects` | Between 1 and 25 selected Entity/Event reads, in request order, under one world/revision envelope. Missing IDs have individual `NOT_FOUND` results. |
| `get_context` | Bounded Entity/Event context, including available historical sources, qualified timing and omissions. |
| `list_connections` | Relationships touching one selected Entity, with endpoint identities and temporal evidence; not a world-wide edge inventory. |
| `get_capabilities` | Enabled scopes, server tools, limits, relay identity status, permissions and semantic preparation state. |
| `describe_operations` | The exact fields of each kind of change. Contains nothing from your world. |
| `get_object_summary` | Identity, timing and sizes of saved sections, without full prose. |
| `read_object_section` | Exact description pages or whole public attributes/tags. |
| `read_context_section` | Historical context sections before the presentation budget, retaining sources and omissions. |
| `browse_facets` | Saved types and reconciled tags for filtering. |
| `read_longform` | Saved reading order, hierarchy, title overrides and underlying object IDs. |
| `browse_maps`, `read_map` | Map identities, descriptions, layers and features; optional date evaluation retains validity and geometry sources. A region is returned as an outline, an outline with holes, or a `polygons` list when it has several separate parts. |
| `read_map_geometry` | The complete saved shape of one path or region, or of one dated state, in pages. If the shape changes between pages, the read ends with a conflict and must start again. |
| `list_marker_icons` | Marker icons with their stable IDs, names and categories; no artwork or paths. |
| `list_attachments` | Saved captions, IDs, order and dimensions; original filenames and paths are excluded. |
| `search_shared_content` | Lexical search in enabled Longform text, map descriptions and attachment captions. |
| `get_image_preview` | A bounded raster preview or map crop with its saved variant identity. |
| `semantic_search` | Optional prepared local Entity/Event search; otherwise explicitly labelled lexical results. |

Object fields describe the saved record. Use date-scoped context to establish
historical state. Saved-field `provenance` identifies the source object; resolved
context attributes retain their available Event/relation sources. A source marked
`unavailable` means provenance was not supplied, not that a supporting Event exists.
Private metadata and credential/path-bearing attributes remain excluded. Image
previews require separate consent. Ordinary authored prose is returned as written.
`omitted_counts.restricted_fields` counts filtered fields without revealing their
names or values. Ordinary attribute names such as **Telepathy** remain visible.

Event reads retain numeric lore dates alongside calendar-aware `temporal` captions,
bounds, precision, qualifiers and unresolved status. `start`, independent `end`,
`authored_duration` and `presence` remain separate. `authored_timing` contains the
typed timing definition, including followed Event IDs and offset units. No active
calendar is invented when one is unavailable. Dependent Event timing uses the
existing solver, bounded to 5,000 relevant Events per request; above that limit,
saved fields remain readable but timing reports `TIMING_LIMIT` as unresolved.

### Browse without a search term

For example, a client can request Events with both tags in a lore-day range:

```json
{
  "kinds": ["event"],
  "types": ["battle", "siege"],
  "tags": ["Northwatch", "Campaign"],
  "date_from": 120,
  "date_to": 180,
  "limit": 25
}
```

Kind and type alternatives use **OR**; requested tags use **AND**, with
case-insensitive tag-name matching. Filter categories combine with **AND**.
Omitted type/tag filters impose no restriction. Date filters require
`kinds: ["event"]`; Entities have no occurrence date. One date bound may be
omitted. The query endpoints are inclusive; authored timing's strict endpoints
remain strict.

Date browsing includes **possible overlap**, with `date_match` distinguishing
`possible` from `definite`. It does not treat an Event's stored representative
coordinate as its full occurrence range. Unresolved timing is excluded from
date matches and counted explicitly. `omitted_counts` and `evaluated_count`
describe only the current candidate batch, not totals for the world.

Browsing evaluates at most 100 candidates per call and returns up to 25 matching
rows in stable kind/ID order. Follow `next_cursor` until `done` is true, even if a
batch has no matching rows. Keep the same filters and limit on continuation.

### Optional lossless compact responses

Object, batch, context and connection tools accept `detail: "compact"`.
The default is `"full"`. Compact mode preserves the same public facts, descriptions,
list membership, timing evidence and omissions, while pooling identical repeated
records when doing so saves bytes. Different projections of the same ID remain
distinct.

Compact `data` has two fields: `content` and `references`. For example, these
illustrative connection endpoints share one referenced Entity:

```json
{
  "content": {
    "rows": [
      {"id": "relation-1", "source": {"$ref": "r1"}},
      {"id": "relation-2", "source": {"$ref": "r1"}}
    ]
  },
  "references": {
    "r1": {"id": "entity-1", "object_type": "entity", "name": "Northwatch"}
  }
}
```

This example omits other relation fields and the outer response envelope.
Reference keys last for one response only. Resolve `$ref` only at typed record
positions: object/batch results, context items, Events, relations, tags and source
records. Authored attribute dictionaries and attribute `value` fields are literal
JSON, including any `$ref` keys written by the author. Reference-table entries
contain expanded records. A response with no useful repetition still uses the
compact wrapper, with an empty reference table.

Malformed batches fail as a whole. Timeouts, world changes and oversized results
also fail the whole request rather than returning an apparently complete batch.

Search returns at most 25 records per page. Connection browsing uses bounded
candidate batches; follow its continuation even when a batch contains no rows.
Changed records invalidate continuation handles: restart the query rather than
combining different revisions. An omission is not evidence that a fact never
existed.

Date-scoped Entity context requires an explicit lore day and preserves Kraken's date
qualifications and source IDs. Saved object fields differ from an Entity's
resolved state at a date. The assistant must retrieve historical context for
historical claims.
Event context uses the Event's recorded date unless an evaluation date is supplied.

Requests have a ten-second deadline and bounded payloads. Large worlds use relevant
context inputs rather than loading unrelated descriptions. **CONTEXT_LIMIT** means
the relevant input set or a connected timing component exceeds its 5,000-record
budget; use search, object reads and connection pages instead.
**RESULT_TOO_LARGE** means the result exceeds the 64 KiB tool-response limit;
use a summary and section reads to recover long descriptions. An indivisible
structured value that exceeds a page still fails explicitly. No apparently complete
shortened value is substituted.

### Recover from a failed read

Failures have `data: null`, a status, a safe `reason_code` and a specific
`suggested_action`. Tool failures retain MCP's error flag. Do not treat a failed
read as an empty successful result.

| Status/reason | Recovery |
| --- | --- |
| `STALE_CURSOR` / `INVALID_CURSOR`, `CURSOR_EXPIRED` or `CURSOR_BINDING_MISMATCH` | Restart the query from its first page with consistent arguments. |
| `INVALID_DATE` / `LORE_DAY_REQUIRED` | Supply `lore_day`; `required_fields` identifies it. Obtain a coordinate from `get_time_context` if the intended date is world Now or the playhead. |
| `TRANSIENT_FAILURE` | Retry with bounded backoff and the same world/revision preconditions. |
| `BUSY` | Queue the read and retry after `retry_after_ms`; reduce concurrent calls. |
| `TIMEOUT` | Retry after waiting, or reduce the request. Queue time counts toward the deadline. |
| `UNAVAILABLE` | Follow the reason-specific recovery below; do not assume sharing is disabled. |
| `PROTOCOL_ERROR` or `INTERNAL_ERROR` | Check the matching connector installation or report the local error; repeatedly enabling sharing is not a general repair. |

`retryable: true` means an unchanged read can recover after waiting. It does not
authorize an endless retry loop. Bad cursors and missing dates need correction,
not repeated identical calls. `restart_required` means previously gathered
investigation/page state must be re-established.

For `UNAVAILABLE`, `NO_ACTIVE_SESSION` means discovery could not find a current
session. It cannot establish whether Kraken is closed, sharing is off or no world
is open: open Kraken, select a world and turn on AI access. When trusted local state
identifies `SHARING_DISABLED`, `SESSION_ENDED` or `NO_WORLD_SELECTED`, the recovery
names that action directly. `APP_UNREACHABLE` means a protected session descriptor
exists but its endpoint cannot be reached; check Kraken and rediscover before
retrying. It does not prove the app is closed.
`WORLD_NOT_READY` identifies a selected world whose database is still loading;
wait for it to finish. Sharing then resumes by itself.

`AUTH_REQUIRED` calls for rediscovery of the local session.
`UNSAFE_DISCOVERY`, `INVALID_DISCOVERY` and `LOCAL_RUNTIME_UNAVAILABLE` call for
checking local permissions, turning AI access off and on or checking the connector
installation respectively. Never put credentials in chat, weaken permission
checks or expose the endpoint to the internet to repair these errors.

Use **one tool call at a time** for consistent investigations. The local server's
admission ceiling is **four pending requests**, shared across clients and HTTP
setup traffic; it is not four parallel database workers. `get_capabilities.limits`
publishes this ceiling, the recommended concurrency of one and the ten-second
deadline. A separate desktop bridge may impose a lower limit; use the stricter
limit. Requests above capacity return retryable `BUSY` rather than claiming
sharing is unavailable.

### Read calendars and choose a lore time

Use `list_calendars` to enumerate saved definitions in the shared world.
`read_calendar_section` without `calendar_id` selects the active saved calendar;
an explicit ID can read an inactive definition without activating it. If no
calendar is active, the result is `NOT_FOUND` / `NO_ACTIVE_CALENDAR`, not an
invented Gregorian calendar. An empty leap-rule list is a valid saved definition.

The `summary`, `months`, `week`, `leap_year_rules` and `year_variants` sections
preserve saved values and ordering. Leap rules expose `interval`, `skip_interval`,
`reset_interval`, `month_index` and `extra_days`. Rule month indexes are zero-based;
calendar date month/day numbers are one-based. The first explicit variant matching
a year replaces its months and skips algorithmic leap rules. Otherwise, all
applicable leap rules add their changes in saved order, using Kraken's canonical
calendar behavior.

For a large definition, page `year_variant_summaries`, then read
`year_variant_months` with its `variant_index`. `week_day_names` and
`week_day_abbreviations` provide narrower week sections. Cursor/revision rules and
whole-record limits still apply; a single oversized value fails explicitly.

`get_time_context` distinguishes three meanings:

- `world_now` is the **saved** world current-time marker.
- `displayed_world_now` and `playhead` are **live view observations**. A displayed
  Now value can differ from its saved value while a queued save is pending.
- `system_time` is a separate real-world UTC observation with the observed local
  offset/timezone label. It is not a lore date or a calendar-rule definition.

Numeric `lore_day` values are authoritative coordinates; zero and negative values
are valid. Unavailable coordinates are null with a reason, never guessed zero.
Captions use the saved active calendar identified by `calendar_id`; without a
calendar, numeric coordinates remain usable and captions are null.
`observed_at_utc` and `view_version` identify the view snapshot: moving the playhead
alone does not change the database revision. The view is captured for the request,
not promised to remain unchanged until the response arrives.

`at_playhead` does not itself fetch the UI cursor. Read `get_time_context`, choose
the intended world Now/playhead coordinate and pass it explicitly as `lore_day`
to dated context/connection reads. These tools do not navigate or change time.

### Audit relationships and attachment access

`get_world_overview.counts.relationships.total_saved` counts saved relation rows
at the response's world/revision. Its endpoint-kind breakdown includes all four
Entity/Event direction pairs and an unresolved-or-ambiguous bucket. Each relation
ID counts once; self-links, parallel rows and reverse edges retain their identities.
These are not counts of date-active facts, inferred associations, WikiLinks or
dependencies stored only inside attributes.

At one unchanged revision, page `browse_relationships` to reconcile the saved edge
IDs, including Event-only edges. Optional `source_kind`, `target_kind` and
`predicate` filters narrow the inventory. Rows contain endpoint identities/kinds
and the saved predicate; attribute bodies are excluded by this inventory tool,
not counted as known absent. It applies no date filter. Continue to use dated
context and connection evidence to establish historical applicability. Do not
derive a global relationship total by summing Entity connection pages.

Context reads always omit attachments. `attachment_access.included_by_this_tool`
and its reason describe that **tool policy**; `session_metadata_scope_enabled`
and `session_attachment_images_enabled` describe the effective grants for this
session. `get_capabilities.scopes` remains the complete scope inventory.
The schema-v1 compatibility value `omitted_counts.attachment_access_disabled: 1`
is a deprecated boolean policy sentinel, **not an attachment count** or proof
that the session's attachment scope is off. It remains in this schema version;
new clients should use `attachment_access`.

Use `list_attachments` for saved metadata when its scope is enabled and
`get_image_preview` for an allowed image read. A scope grant establishes permission,
not that an attachment record or decodable asset exists. A metadata listing alone
does not verify file availability; preview failures must not be interpreted as
unavailable world sharing.

### Keep one investigation consistent

Each tool accepts optional `expected_world_id`, `expected_revision` and
`expected_session_generation`. Begin with `get_active_world`, then pass its
identity, revision and generation to subsequent reads. If a precondition fails,
the tool returns **WORLD_CHANGED** without replacement-world facts. Restart the
investigation instead of combining old and new evidence.

Section tools return `done`, `next_cursor` and source identity. Follow continuations
with unchanged arguments. Text pages contain exact authored characters with
`offset`, `until` and `total_length`, measured in Unicode characters; a page contains
at most 8,000 characters and may be smaller to fit the byte budget. Historical
description pages retain their source on every page. `done` describes that section,
not the completeness of all world knowledge; inspect `omitted_counts` too.

`search_world` keeps stable identity ordering by default. Request
`ranking: "relevance"` for exact-name, prefix, name-substring and description-match
priority. Type alternatives use OR and tags use AND. Unicode matching preserves
original spelling; description excerpts include original character offsets.

`semantic_search` returns a bounded top-K result without continuation, including
when it falls back to lexical matching. Lexical fallback reports `truncated: true`
and `partial: true` when more matches exist; use `search_world` to page through
lexical matches. Its `done: true` means that top-K request has finished.

### Share additional saved content

Under **What assistants can read**, select only the content you want to share. A
change applies immediately, also to connected assistants, and stays until you
change it again.

`search_shared_content` searches the enabled scopes by default. Explicitly asking
for a disabled content kind returns **SCOPE_DISABLED**.

Longform reads return saved structure and references to existing Entity/Event
text, rather than a second manuscript. Deliberately excluded entries stay excluded.
Map reads distinguish saved visibility, date-qualified validity and resolved
geometry or position. An uncertain or unresolved presence is not definite location
evidence. Read a map's `description` section for long notes.

Image access also requires map or attachment sharing. Previews are raster images,
at most 1,024 pixels on the longest edge; normalized map crops
`[left, top, right, bottom]` return tiles at most 512 pixels per edge. Map metadata
lists exact `variant_id` values for the base image and saved raster states. A preview
does not render vector overlays or promise the same raster colour treatment as
Kraken's map view. Original downloads and OCR are unavailable.
Use the map's paged `images` section when its metadata says the variant list is
incomplete.

Image results have a separate 512 KiB ceiling. Source assets above 64 MiB or
64 million pixels, unsupported formats, missing assets and files outside the world's
managed assets are unavailable. Previews strip embedded metadata and retain source
identity, dimensions, crop and an asset revision. They may be sent to the assistant's
AI provider just like text already returned.

### Prepare optional local semantic search

1. Under **What assistants can read**, select **Semantic search, using the local
   model**.
2. Preparation starts automatically while a world is open. Wait for
   **Semantic search: ready**, then request `semantic_search`.

Preparation uses the configured sentence-transformers model only when already
installed locally. It never downloads a model or uses an external embedding
provider. If preparation is unavailable, check the configured local model and
choose **Retry semantic search**. Lexical search remains available meanwhile.

Preparation copies public Entity/Event fields in bounded background steps. The
prepared index and local model stay in memory for this session so queries reuse
the loaded model. It supports up to 50,000 objects and
64 MiB of public text. Map notes, captions and document structure are not
semantically indexed. Saved changes trigger automatic preparation again after
edits settle; results use labelled lexical fallback until the updated index is ready.
Clear the choice to cancel preparation and release the index and model.

If the model is unavailable, the scope is disabled or the index is unprepared or
stale, results say `effective_search: "lexical"` and include a fallback reason.
Semantic scores express relevance, never confidence that a fact is true. Search
still works without a model. Installed-model and independent desktop-client
acceptance are recorded separately from mocked inference and protocol tests.

(help-mcp-enable)=

**Let AI assistants use Kraken** shares the open world with every assistant set up
on this computer. It stays on across restarts and worlds until you turn it off.
The choices below it set what assistants can read and change, once for all
assistants and worlds. They apply immediately. Assistants cannot change them, ask
for more access or install models. **Connect an assistant** only changes the
assistant's own configuration. **Review proposals** appears when a held change
needs your decision.

(help-mcp-activity)=

**Activity details** shows the latest 200 requests in memory: operation, returned
record IDs, outcome, elapsed time and byte count. It does not store query text,
returned prose or credentials. Closing Kraken clears this history.

### Generation comparison controls

Preparation accepts an explicit operation and `include_undated` reference choice.
Optional `include_world_context`, `include_retrieved` and `include_spatial` flags
override task defaults for deliberate evidence comparisons.
Revise and Condense use source-only defaults. Use `instruction` to append text
to the exact baseline, or `max_tokens` to change only the output allowance.
Use `exclude` to remove optional `authoring`, `retrieved` or `spatial` sections
while preserving the surrounding prompt text. These options can be combined.
Setting `order`, `headings` or `separator` explicitly rebuilds the layout from
the retained frozen blocks. The selected subject and original task are required
in every trial. Variants are temporary and belong to the current session.

Job state `completed` describes execution. Separate `completion_status` reports
`complete`, `incomplete` or `unknown` provider termination. `findings` reports
mechanical structure changes; factual fidelity remains unverified. Prompt token
estimates use UTF-8 length, independently of actual provider usage totals.

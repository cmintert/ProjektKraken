# Local MCP authoring engineering baseline

At e9254bbe the connector opens a new HTTP client for each call. The server
uses stateless HTTP and one discovery bearer per sharing generation. Neither a
connection nor the bearer identifies a logical author. Keep discovery read-only.
Bind authoring work to a separately authenticated connector instance and discard
it on disconnect. Permissions come from one saved access policy (KRT-297), not
from the connection.

The manifest ID survives a reopen but package import generates a new UUID.
Bind worker work to the current activation as well as that ID. A path alone
cannot distinguish reopening the same database. Reject ambiguous identities.
A portable archive copies the database, so exclude administrative records
and their history from the archive copy before distribution.

The read revision covers a wider scope than one edit. Capture each target,
dependency and endpoint from saved state with its tags. Recheck inside the
worker transaction. Keep unsaved editor drafts out of those snapshots and
block overlapping writes. Use the existing batch TimingChangeRequest and
check both the plan fingerprint and the source snapshot.

execute_with_history rolls back failed results and includes history and
acknowledgement state. CompositeCommand.undo tolerates child failures.
Use strict child failure propagation for authoring. Check authority immediately
before the outer transaction commits, after staging the receipt and history.
Never use a GUI callback inside a worker transaction.

## Baseline evidence

54 existing transport, architecture, coordinator, timing and composite tests
plus the failed-command rollback test passed on Windows. The original transport capped
requests at 16 KiB including JSON-RPC overhead, four pending calls and ten
seconds. Twenty 1 KiB descriptions alone exceed that byte limit. Enforce
counts and encoded size independently. Measure actual workload latency before
release. This baseline does not establish client isolation, crash recovery,
draft safety or packaged behaviour.

## Access policy and workload limits (KRT-297, KRT-261)

`AccessPolicy` in `src/core/mcp_access.py` is the only set of permissions. It
holds the main switch, read scopes, change groups and whether changes wait for
review. `AccessController` saves it in local application settings, outside every
world, and restarts sharing after a restart, world change or failed start. It
applies to all identified assistants. There is no request tool and no per-session
decision, by founder decision.

`Authority.check` compares the policy at the time of each step, so widening access
applies at once. Narrowing gives every connected process a new epoch, which
invalidates work admitted earlier. Queued reads end with `SCOPE_DISABLED`. A
refusal returns `NOT_ALLOWED_IN_SETTINGS`. `ACCESS_CHANGED` means the work is
outdated and can be retried. Connectors without a profile stay read-only.

The active world, overview and capabilities share an authoring snapshot.
`read_only` means the assistant cannot submit even a proposal.
`saved_world_writes` means direct commit is allowed within the listed groups.
Local generation experiments and preview sharing are independent. Use `operation_permissions` to discover required
groups. Keep the original `expected_revision` from identified object reads.
An error field such as `operations[1].lore_date` uses the original zero-based
array position. Recover an uncertain submission with `get_changeset_status`
using the same profile, world and idempotency key before any retry.

### Transfer a local image through a shared folder

Every assistant hands over images through a folder on the Kraken computer. If
`media` is allowed, check `get_capabilities.data.media_import.transfer_state`.
For `unconfigured`, ask the user to choose an image folder in Kraken. Only the
Integrations page can change it, and it serves every assistant. A client cannot
supply a source filename.

1. Call `prepare_image_transfer(workspace)` with an existing absolute local
   directory under that parent. Write the returned `challenge` as ASCII
   without a newline into the existing `destination` from the client sandbox.
2. Call `verify_image_transfer(transfer_id)` within 120 seconds. Reuse the
   verified ID only in this workspace and session. Preparing another workspace
   invalidates the previous ID and unfinished reservations.
3. Call `prepare_image_import(transfer_id, byte_count, sha256, purpose)` for
   each raster file up to 32 MiB. Write exactly that many bytes in place. Avoid
   atomic replacement and hard links. Keep the image bytes out of MCP arguments.
4. Call `stage_image(import_id)`, poll `get_image_import_status`, and submit
   `attach_image` with the staged image ID. Normal validation, quota, review
   and undo rules apply. If the sandbox cannot write the destination, use
   `request_image_selection`.

`purpose` is `gallery_image` by default. Gallery images become WebP, and their
`sha256` is optional. A `map_background` needs `sha256` and keeps its exact
bytes. It must be a static PNG, JPEG or WebP image of up to 64 million pixels
without a camera rotation tag, and `attach_image` refuses it. Only `create_map`
accepts one. A failed job reports `reason_code` and `suggested_action`.

There is no upload over HTTP. The client's sandbox decides whether its commands
can reach the Kraken computer's loopback address, and the Codex `mxc` sandbox
blocks it. An earlier upload route was removed for this reason before any
release. It is in the Git history from `ee496158`.

Some clients shrink a tool's input schema over 5,000 bytes and then drop nested
detail. The Codex source does this, and it left every changeset operation empty
in a ChatGPT desktop session. The changeset tools therefore advertise one outline
with every operation and field name, and `describe_operations` returns the exact
shapes as a result. Keep every input schema under 5,000 bytes;
`tests/unit/test_mcp_tool_schemas.py` checks it. The worker still validates the
full payload.

Kraken's log records each assistant call with its status, code, reason and
duration, plus applied proposals, refused review actions and why staging failed.
A validated or submitted change adds its operation names, a short hash of the
request key and, for `confirmation`, whether it was missing, the plan ID, an
unknown value, or the fingerprint of the latest or an older validation. A right
fingerprint with `CONFIRM_TIMING` means the plan changed between the two calls.
It never records other arguments, names, text, paths, tokens or record IDs. Search for `MCP call` and `MCP image staging failed`. A client that fails before
calling Kraken leaves no such line.

Keep transfers cheap for the client's model: never return file bytes, and tell
clients to trust the checksum instead of opening the image. The server
instructions tell clients to display a generated picture, ask the user to save
it, and then call `request_image_selection`. Extracting the image data in the
client is unreliable and can exhaust the conversation's context.

Kraken cannot notify a client that the user has picked an image. In the
connector, `get_image_import_status` therefore checks every two seconds and
returns when the state is final or after 40 seconds. A slow reply cannot extend
that limit: the connector drops the request and returns the last known state.
A client that connects to Kraken's HTTP server directly gets the current state at
once and must poll.

### Change maps (KRT-300)

Every map operation needs the `change_maps` group, the `maps` read scope and
`create` or `modify`. `create_map` also needs `media`.

| Operation | Fields besides `operation` |
| --- | --- |
| `create_map` | `temp_id`, `name`, `staged_image_id`, `description?` |
| `create_map_layer` | `temp_id`, `map`, `name`, settings? |
| `update_map_layer` | `id`, `map`, `name?`, settings? |
| `create_map_feature` | `temp_id`, `map`, `object`, `feature_type`, `position` or `geometry`, `label?`, `icon_id?`, `layer?` |
| `update_map_feature` | `id`, `expected_revision`, `label?`, `position?`, `geometry?`, `icon_id?` |
| `create_map_state` | `temp_id`, `feature`, `geometry`, `timing` |
| `update_map_state` | `id`, `expected_revision`, `geometry?`, `timing?`, `expected_states_revision` with `timing` |
| `remove_map_state` | `id`, `expected_revision` |

Layer settings are `parent`, `index`, `visible`, `opacity`, `mutually_exclusive`
and `notes`. `timing` is `{lore_date}` or `{event, endpoint, offset_seconds?}`.
References are a saved ID with its revision or the `temp_id` of an earlier
operation. The revision is `expected_revision` for a map, object or state,
`expected_layers_revision` for the map of a layer operation, and
`expected_states_revision` for the feature of a new state.

- `src/commands/mcp_spatial_planning.py` runs map operations in the given order,
  after records, relations and the Event timing plan. It only builds existing
  commands, so a build from before this feature can still load the history. Such a
  build does not restore a corrected feature on undo after a restart, because its
  `UpdateMarkerCommand` does not store the earlier values.
- `prepare` runs at submission, in review and again inside the write transaction.
  All stale references are reported together in `conflicts`. A conflict that first
  appears inside the transaction returns `REVALIDATE_CHANGESET` without details.
- A feature's layer node has the ID of its Entity or Event. Its name is the label,
  so `update_map_layer` refuses to rename it. Locked nodes, the root and the base
  map are protected.
- A second shape at the same second fails with `STATE_TIME_TAKEN`. An Event change
  is never refused because of a border.
- An Event change that moves borders needs only `modify`. Without the `maps` read
  scope, `without_map_details` removes border, map and map feature consequences
  and border notices from the answer. Stored proposals and receipts stay
  complete, so native review and a later permission show them.
- The background is written from the staged bytes. `.mcp-recovery` holds a record
  until the change is complete. If Kraken ends in between, the next start removes
  the file unless a saved map uses it.
- An open edit or unsaved painting on the same map blocks the change. An edit that
  does not name its map counts as overlapping. Maps reached only through borders
  that follow a changed Event count as changed. Every editing session emits
  `draft_started`, so work opened after dispatch also stops the transaction. Raster
  painting counts from the mouse press, before the buffer changes.
- One staged image cannot be both a map background and a gallery attachment in the
  same batch (`IMAGE_PURPOSE`).
- After a batch, undo or redo, `changed_maps` in the command result reloads the maps.

Run `python -m scripts.benchmark_mcp_authoring` for the local synthetic probe.
The Windows run used a fresh SQLite database per case, a worker thread,
mixed Entity, Event and relationship creation, transaction history, receipts,
Python allocation tracing and a 10 ms Qt timer. Times cover validation through
commit. The probe bypasses the old shared throttle and varies only its own
operation ceiling. It excludes transport and rendering.

| Operations | 64 KiB | 128 KiB | 256 KiB |
| --- | --- | --- | --- |
| 20 | 56 ms | 38 ms | 43 ms |
| 50 | 82 ms | 78 ms | 91 ms |
| 100 | 159 ms | 149 ms | 155 ms |

Each cell is one observation. Peak traced allocations ranged from 987 to
2671 KiB and the longest timer gap was 16 ms. Validation took 8–37 ms, so the
old 200 ms shared interval could block every immediate submission. Validation,
submission and status now each retain a separate 200 ms interval.

The middle candidates leave headroom for larger worlds and native proposal
review. Allow 128 KiB including JSON-RPC overhead and 50 operations. Keep
20 dependencies, 20 pending proposals per client, four in-flight requests and
the ten-second deadline. Reject oversized batches as a whole. Confirm on
packaged clients and representative worlds before raising limits further.

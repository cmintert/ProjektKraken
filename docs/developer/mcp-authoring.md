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

### Upload a local file

`prepare_upload(purpose, byte_count, sha256)` is the preferred route. It
needs the `media` group and no shared folder. The client must reach the
Kraken computer's loopback address. WSL2 in its default network mode and
other machines cannot.

1. Compute the size and SHA-256 in one shell call.
2. Call `prepare_upload` with purpose `gallery_image` or `map_background`.
   Preparing the same file again in the same session returns the same upload.
3. Replace `<FILE>` in the returned command and run it. It needs `curl`, asks
   for the stored offset, sends the rest, retries a lost connection up to four times and
   prints one line.

| Line starts with | Meaning |
| --- | --- |
| `OK` | The checksum matched. The line contains the `staged_image_id`. |
| `PENDING` | Staging took longer than 25 seconds. Poll `get_image_import_status`. |
| `INTERRUPTED` | Run the same command again. |
| `ERROR` | A reason and the next step. |

The route (`src/integrations/mcp/upload_route.py`) answers `HEAD` and `PATCH`
at `/upload/<import_id>` on the MCP port. It keeps the `Host` and `Origin`
checks but refuses the session bearer. Each upload has its own token, fixed to
one connected process, purpose, length and digest. Two uploads run at once. A transfer
ends after 10 idle seconds or 120 seconds in total and can then resume.

`src/services/mcp_uploads.py` holds partial files as delete-on-close temporary
files in local application data. Revocation, expiry after one hour, discard,
disconnection, a world switch and stopping sharing remove them. So does a
crash. The next app start removes what a power cut left behind. Declared sizes
count toward the 256 MiB quota and the limit of 20 jobs per client. Kraken
checks the digest first and the session and permission again before staging.

Gallery images become WebP. Map backgrounds keep their exact bytes. They must
be static PNG, JPEG or WebP images of up to 64 million pixels without a camera
rotation tag, and `attach_image` refuses them. No tool creates a map from one
yet.

Kraken's log records each media tool call, and each submitted or validated image
attachment, with its status, code and reason. It also records upload outcomes and
why staging failed. It never records arguments, paths, tokens or identifiers.
Search for `MCP media call`, `MCP upload` and `MCP image staging failed`. A
client that fails before calling Kraken leaves no such line.

Keep transfers cheap for the client's model: never return file bytes, never
add progress output, and tell clients to trust the checksum instead of opening
the image. The limit is 2,000 tokens per transfer. Measurements are in
`docs/ux/evidence/krt296/README.md`.

### Transfer a local image through a shared folder

Use this when the client cannot run the upload command. If `media` is allowed, check
`get_capabilities.data.media_import.transfer_state`. For `unconfigured`,
ask the user to choose an image folder in Kraken. Only the Integrations page
can change it, and it serves every assistant. A client cannot supply a source filename.

1. Call `prepare_image_transfer(workspace)` with an existing absolute local
   directory under that parent. Write the returned `challenge` as ASCII
   without a newline into the existing `destination` from the client sandbox.
2. Call `verify_image_transfer(transfer_id)` within 120 seconds. Reuse the
   verified ID only in this workspace and session. Preparing another workspace
   invalidates the previous ID and unfinished reservations.
3. Call `prepare_image_import(transfer_id, byte_count)` for each raster file
   up to 32 MiB. Write exactly that many bytes in place. Avoid atomic replacement
   and hard links. Keep the image bytes out of MCP arguments.
4. Call `stage_image(import_id)`, poll `get_image_import_status`, and submit
   `attach_image` with the staged image ID. Normal validation, quota, review
   and undo rules apply. If the sandbox cannot write the destination, use
   `request_image_selection` or the private reservation without arguments.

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

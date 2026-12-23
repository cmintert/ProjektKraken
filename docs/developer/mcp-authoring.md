# Local MCP authoring engineering baseline

At e9254bbe the connector opens a new HTTP client for each call. The server
uses stateless HTTP and one discovery bearer per sharing generation. Neither a
connection nor the bearer identifies a logical author. Keep discovery read-only.
Bind authoring to a separately authenticated connector instance. End grants
on disconnect or loss of identity continuity. Do not recover grants from disk.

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

## Session access and workload limits (KRT-261)

Use `get_capabilities` to match the session code before requesting access.
The active world, overview and capabilities share an authoring snapshot.
`read_only` means the session cannot submit even a proposal.
`saved_world_writes` means direct commit is authorised within the listed groups.
The first native authoring confirmation includes `media` by default. The
request keeps the original groups. The native preview shows the proposed
grant, including image access, before the user decides. An explicit opt-out
survives unrelated extensions. Check the effective groups before importing.
Local generation experiments and preview sharing are independent. Use `operation_permissions` to discover required
groups. Keep the original `expected_revision` from identified object reads.
An error field such as `operations[1].lore_date` uses the original zero-based
array position. Recover an uncertain submission with `get_changeset_status`
using the same profile, world and idempotency key before any retry.

### Transfer a local image

After confirming the effective `media` grant, check
`get_capabilities.data.media_import.transfer_state`. For `unconfigured`,
ask the user to select a parent in Kraken. Only the native settings panel
can change this profile preference. A client cannot supply a source filename.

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
submission and status now each retain a separate 200 ms interval. A denial or
revocation throttles new prompts for 30 seconds. Approved extensions can be
requested immediately. Repeated covered requests return the current decision.

The middle candidates leave headroom for larger worlds and native proposal
review. Allow 128 KiB including JSON-RPC overhead and 50 operations. Keep
20 dependencies, 20 pending proposals per client, four in-flight requests and
the ten-second deadline. Reject oversized batches as a whole. Confirm on
packaged clients and representative worlds before raising limits further.

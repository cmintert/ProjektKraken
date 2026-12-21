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
plus the failed-command rollback test passed on Windows. The transport caps
requests at 16 KiB including JSON-RPC overhead, four pending calls and ten
seconds. Twenty 1 KiB descriptions alone exceed that byte limit. Enforce
counts and encoded size independently. Measure actual workload latency before
release. This baseline does not establish client isolation, crash recovery,
draft safety or packaged behaviour.

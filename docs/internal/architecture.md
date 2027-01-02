# Architecture and Threading

## Map hierarchy integrity

`MapHierarchy` in the core layer owns copied map snapshots and interprets parent
references independently of legacy roles. Traversal is iterative; proposed moves
validate ancestry and the complete subtree against the five-level limit.
Repository traversal delegates to this model, including the map deletion guard.
Diagnostics report legacy role inconsistencies without rewriting authored data.

`ChangeMapParentCommand` owns structural mutation and deep before/after snapshots
of only the hierarchy keys. It uses the worker-owned database through the normal
command path and preserves unrelated attributes on undo. The command is registered
for serialization and is used by the hierarchy authoring workflow. Legacy
master/detail commands remain registered for compatibility with saved history.

`MapHierarchyCoordinator` receives explicit `MapHierarchyPorts` callbacks and view
access rather than the map widget or application window. It owns provisional
placement intent, expected hierarchy
snapshots, command acknowledgement and hierarchy presentation over cached map
records. `MapHandler` delegates its existing hierarchy entry points to it, while
`AppCoordinator` composes it with the existing protected-edit guard and queued
worker acknowledgements. No new worker slot, SQL access in the GUI, or
ConnectionManager responsibility is introduced.

The temporary hierarchy dialog collects intent. The parent picker supplies a
suggested image placement; the existing footprint editor owns direct manipulation
and the shared Apply/Cancel lifecycle. Confirmation submits one structural command.
Failure retains the preview; externally changed hierarchy retains the preview
with Apply disabled until explicit cancellation. Ancestor breadcrumbs and direct
children use canonical parent references. Viewport state stays within the GUI
thread and is restored on return or cancellation.

`map_reparenting` computes A2 placement proposals over detached snapshots. It
composes source-to-root and inverse destination-to-root affine transforms within
a registered hierarchy, rejecting missing, invalid or numerically unstable
alignments. The result must be representable in the existing version-1
`aspect_locked_affine` format; shear and reflection require explicit manual
placement. No approximation or new registration format is introduced.
`PreserveMapPlacementCommand` recomputes on the worker and guards hierarchy
snapshots for the source and both ancestry chains before mutation or redo.
Inherited before/after snapshots provide exact, restart-safe undo and redo while
retaining unrelated attributes. Descendant registrations and local coordinates
stay unchanged. The parent picker displays service-supplied availability; the
coordinator resolves protected edits before dispatch without navigating the canvas.

## Connected map display

`MapCoordinates` validates saved registration chains and caches full affine
map-to-map transforms within a shared root. Unlike reparenting, a derived display
can represent shear without persisting a new registration format.
`MapProjector` resolves trajectories at the playhead, source visibility/time,
authored target precedence, ambiguity and conservative scale eligibility. Frames
contain source identity and normalized display coordinates, never new markers.

`MapProjectionReader` is a feature-owned QObject moved to the existing database
thread. It reads through repositories without repairing invalid saved tracks;
cached snapshots invalidate after commands, map/world/calendar changes. Requests
and results contain serializable values. `MapProjectionCoordinator` coalesces
changes with one request in flight and rejects obsolete generation replies.
`connected_map_composition` wires narrow ports through AppCoordinator. No new
DatabaseWorker, MapHandler or ConnectionManager feature responsibility is added.
The opt-in overlay is separate from authored scene items and the Layers tree.
Source-map navigation follows the existing protected-edit route.

`ProjectedGeometry` is an ephemeral, serializable multipolygon/multiline display
model. The shared projector resolves canonical dated geometry, compares complete
unclipped representations (including point-versus-geometry conflicts), then uses
Shapely affine transformation and unit-map clipping. Every surviving polygon,
hole and line component is retained. Screen-dependent, topology-preserving
simplification uses a half-pixel error budget and falls back to unsimplified
geometry if component or hole counts change. Source topology is cached by marker
and immutable state identity. Invalid source topology is reported without anchor
fallback, repair or persistence. The overlay uses independent odd-even rings and
one selectable source item across all fragments; authoring and Layers remain local.
Capture serializes detached source inputs on the database thread; chronology,
topology and projection run on a dedicated feature calculation thread. One
coalesced pipeline owns both stages, cached geometry and orderly shutdown. No
database connection or live QObject enters calculation. A blocked-calculation
regression verifies that queued database reads still complete.

## Persistent command history

`HistoryStore` owns the version-2 per-world stack manifest in `system_meta`.
The manifest, rather than timestamps or applied flags, defines the reachable
undo/redo order. `HistoryService` serializes commands and fails closed if an
active record cannot be reconstructed. Session-only authoring actions establish
restart boundaries; pruning retains only contiguous reachable stack suffixes.
An expression index resolves active command identities from the bounded manifest
without decoding archived command rows on each edit.

`execute_with_history` owns the outer command/history transaction behind the
existing worker entry points. `command_transactions` defers command callbacks
until that transaction completes and restores command retry state on rollback.
Asset stores journal only touched files in temporary storage so failed history
writes restore raster, attachment and command-artifact files as well as SQL.
Rollback-hook failures still trigger file recovery. Content digests distinguish
owned writes from independent replacements, which remain untouched; recovery
continues for other safe files. A recovery failure retains its temporary directory
and logs the failure instead of deleting the recovery material. No new worker slot,
window responsibility or database-service feature API is introduced.

Migration 006 resets legacy command rows after the existing recovery-bundle
verification. Original history/artifacts remain in that bundle; old artifact
files are conservatively retained in the world rather than deleted on upgrade.
Startup delivers detached undo/redo stack dictionaries; the GUI reconstructs
them without database access and ignores snapshots for another active world.

## Portable type color assignments

`CategoryPaletteCoordinator` coalesces confirmed world-load and command signals.
Its feature-owned `CategoryPaletteTask` runs on the existing database thread,
using `CategoryPaletteRepository` to read distinct saved Entity/Event types and
atomically extend `explorer_category_palette_v1` in `system_meta`. These are
derived presentation preferences, like initial settings policy, rather than lore
commands or undo history. Existing assignments remain reserved when a type is
removed. Database backup/portable copies carry the mapping; read-only databases
receive a detached mapping without writes. Unsupported stored schemas are retained
and logged instead of being overwritten. No worker slot, main-window responsibility
or cross-thread database access is introduced.

Queued snapshots carry database identity, initialization generation and request
sequence; stale or failed replies cannot replace the current mapping. The source
model only renders supplied assignments and preserves rows, selections and checks.
There is no type vocabulary or fallback hash in the view. Until the snapshot
arrives, existing Entity/Event identity colors apply. Theme-owned slots retain
their identity across palette changes, with written types as the non-color cue.

## Optional local MCP access

Generation integrity uses pure Markdown-aware checks in `generation_quality`.
Both review and session experiments retain provider termination separately from
mechanical findings and unverified factual fidelity. `generation_context_policy`
selects generation-only evidence from detached Entity context: weaker associations
are excluded and undated baseline references require opt-in in dated modes. Human
World Context and saved state are unchanged. Preview retains exact selected text
and omission warnings; Entity and Event use the same background preparation.
Task operations and Auto/Manual allowance settings travel with world preferences.

Local generation experiments use a separate, explicitly opted-in session scope.
The shared `GenerationWorker` lives in the services layer; its original GUI import
remains available. `GenerationExperiments` owns bounded, in-memory jobs and frozen
prompt evidence. The existing database-thread task captures saved subjects and
preferences, then verifies the revision again after background preparation.
Prepared snapshots cross queued boundaries as detached dictionaries. Inference
uses the same worker as desktop generation, with pinned loopback-only transport.
Factual reads still reject lore revision changes; prepared experiments retain
their original revision until sharing is revoked. Generation never enters the
command or editor-application paths, and does not write AI audit content.

`McpCoordinator` receives narrow world/database providers and the existing DB
thread. Its feature-owned `McpReadTask` executes fixed reads under a scoped SQLite
authorizer and returns detached factual snapshots. `McpReadService` adapts existing
World Context and connection browsing rather than defining another context model.
The HTTP SDK adapter and stdio connector never query SQLite or import GUI code.
Their session broker owns bounded futures and immediate credential revocation.

Composition is isolated in `mcp_composition`; the Settings form emits intent and
renders snapshots. There are no MCP worker slots or longform-server routes.
`AccessController` owns one saved access policy for all assistants and worlds and
restarts sharing under it. Windows discovery uses DPAPI, current-user/SYSTEM
ACLs, exclusive ownership and atomic publication. The console relay uses neither
the CLI nor a separate database connection. Large worlds discover relevant context
inputs without loading unrelated prose. Relevant input sets and complete connected
timing components retain a 5,000-record ceiling. The shared context builder accepts
detached inputs and can expose sections before its presentation budget, preserving
ordinary UI defaults. Image decoding and offline-only embedding inference use
cancellable helper processes outside the GUI and database threads; completion
returns to the worker for a fresh revision check. Semantic scope opt-in starts
preparation after secure session activation. Saved changes debounce an automatic
refresh; Stop cancels pending work, and preparation identities reject older status
callbacks. Preparation yields between worker snapshots and stores public-fact
vectors in session memory. Unavailable preparation requires local retry rather
than a repeating model-load loop.
The prepared helper retains the offline model for warm queries; clearing the index
kills that process, including in-flight work. Framed requests are serialized in
the feature executor, without blocking Qt's GUI or database event loop.
Additional content scopes require local intent; MCP has no preparation or
scope-changing tool. Automatic preparation belongs to the opted-in local session.
Both transports retain native image content and structured sources.
Audit readers use feature-owned calendar/time services and a fixed-query
relationship repository. Saved relation counts and keyset pages include Event-only
edges and unresolved endpoint buckets; they do not infer date applicability.
Time observations arrive through GUI-owned providers, with a view version separate
from DB revision; saved Now and calendar captions remain worker-owned reads.
Typed failures retain safe causes across SDK exception groups and both transports.
Unavailable discovery never implies an unobserved app/world state. The four-request
admission ceiling is shared across clients; recommended tool concurrency is one.
See [setup and privacy](../user/local-ai-access.md) and
[initial verification](../ux/evidence/krt139/README.md) and
[audit verification](../ux/evidence/krt151-155/README.md).

## Activity workspace layouts

`WorkspaceCoordinator` owns activity activation and custom workspace management.
It receives the existing shell, a machine-local `WorkspaceStore`, a read-only
selection-type provider and a Focus writing exit callback. It does not receive
MainWindow, database services, workers or commands. Presets are detached data in
`src/core/workspaces.py`; the GUI rail emits intent independently of panel registration.

The local `activity_workspaces_v1` collection wraps existing layout-version-2
snapshots, active ID, names, custom creation baselines and global rail display.
Layouts are captured before switching, debounced after settled changes and flushed
on close. Legacy current/named layouts migrate once; recovery keys remain intact.
Workspace reset clears built-in arrangements while retaining custom named resources.
This state is excluded from portable worlds and world command history.

The shell suppresses intermediate panel activation during layout construction and
publishes final visible panel activations once after all zones are ready. Existing
deferred Graph/Longform hydration remains authoritative. Switching reuses widgets
and documents; it never navigates to an object or prompts to save a retained draft.
Only existing Focus writing presentation exits before an actual switch.

## Worker semantic indexing

`WorkerSemanticIndexService` owns the pending embedding queue, cached
`SearchService`, Windows native-model probe, index rebuild, and semantic
suggestion query. It is a plain Python object invoked through the existing
`DatabaseWorker` Qt slots on the database worker thread. The worker retains its
public slots and signals; the service receives the current worker-owned database
service only for each operation and emits through narrow notification callbacks.
Database reinitialization, failed initialization, and cleanup discard cached
search and pending work. The native-model probe remains once per worker lifetime.
The historical 1,990-line worker reference remains recorded in the architecture
test, with an explicit 1,864-line ceiling after this extraction.

## Simple-load failure reporting

`DatabaseWorker` retains its event/entity/map load slots, database access, guards,
success signals and thread ownership. A private reporter owns only a safe
operation/type/stack-location error log and the existing user-facing error signal.
It cannot execute or dispatch operations. Failed loads do not emit empty loaded
snapshots or completion signals; successful empty results still replace displayed
data. An additional dataset-specific failure notification is queued to the data
coordinator: a pending event/entity load failure terminates startup once with
`False`, releasing the existing splash without reporting empty success. Later
results cannot replace that terminal outcome. See
[worker failure contracts](worker-failure-contracts.md) for the bounded
inventory, consumer regression and verification evidence.

## Spell-check lifecycle and presentation

`SpellCheckController` is a GUI-thread QObject parented to a standard `QTextEdit`.
It owns the debounce timer, lazy LanguageTool thread/worker, settings generation,
request snapshots, matches, spelling actions and transient underlines. Requests
and results use explicit queued delivery; the worker receives detached text and
settings, never editor/document objects. The view retains standard context-menu
composition and wiki-link actions. Settings live in the separate
`SpellCheckSettingsDialog`, re-exported at its original import location.

Results require the current enabled request, settings generation, document
revision and rendered plain text. Edits, replacement, settings changes and
shutdown invalidate pending work. Theme refresh recolors existing underlines;
Qt highlighter-only revision changes refresh valid match revisions without
changing authored text or undo history. Suggestions still use ordinary text undo.

Closing stops scheduling and joins the current worker; showing a surviving view
resumes scheduling. Parent/editor destruction invokes cleanup while the child
controller still exists, without accessing the dying editor. No forced thread
termination or HTTP cancellation is introduced: closing can still wait for the
current request. Dependency guards prevent spelling state or thread ownership
from returning to `WikiTextEdit`. See [KRT-39 evidence](../ux/evidence/krt39/README.md).

## Temporal entity edit planning

`TemporalEntityEditPlanner` transforms detached entity, expected-owner, patch,
metadata and source-relation snapshots into a local edit plan. It owns baseline
changes, payload patching and ordered dated groups, with no persistence, Qt,
clock or ID-allocation dependencies. Its output owns nested values independently
of inputs and separates original from updated relation snapshots.

`TemporalEntityEditCommand` retains fresh comparison/conflict checks, distinct
source-record reads, undo state, payload validation, tag synchronization and all
writes inside the existing `BaseCommand` transaction. Dated relation ordering is
calculated after earlier writes, and the final checkpoint is built in that same
transaction. Planning errors retain the existing validation diagnostics. Plans
are not persisted: history retains the original intent and undo snapshots, and
redo prepares another plan. UI draft preparation remains KRT-40's separate
responsibility. See [KRT-42 evidence](../ux/evidence/krt42/README.md).

## Relation presentation and inline policy

The pure core relation-presentation helpers own existing captions, suggestions and
inline preview calculation. A separate core policy helper owns the existing inline
reversal assessment. Widgets retain rendering, groups, temporal summaries, drafts
and signals; authored persistence and exact undo boundaries are unchanged. See
[Relation handling boundaries](relation-handling.md) for the consumer inventory,
compatibility rules and deferred vocabulary integration contract.

## Offline Help capability

The Help coordinator owns contextual invocation, read-only navigation, search
intent and companion ownership. Its inspection controller handles native Qt
What's This pointer events, explicit pointer/focus explanation shortcuts and
transient popup input. Production composition registers
explicit control meanings and read-only region providers; widgets emit intent
and render snapshots. HelpSearchService ranks validated HelpSearchDocument
snapshots without Qt. HelpBundleService confines generated content and assets
to the version-matched offline bundle. None of these components query world data,
execute commands or add database-worker slots. GUI-local weak origin references
and native popup/registration metadata never cross worker boundaries.

## Timeline reconciliation and packing

`TimelineEventPreparationService` prepares full replacements and ordered mutation
batches without Qt or persistence. Its GUI-local result retains Event identities,
lists upserts/removals and accumulates geometry invalidations. `TimelineView`
continues to own graphics items, drop lines, group duplicates, scene updates,
debounce, initial fitting and navigation. No command or database boundary moves.

`TimelineLanePacker.measure_events()` resolves the current calendar and existing
item/text geometry on the GUI thread. Frozen `TimelineLayoutInput` records contain
only event ID, start/end lore days (including gap) and height. Both synchronous and
grouped packing use `pack_timeline_intervals()`; the asynchronous `LayoutWorker`
uses the same pure calculation with detached records. No live Event, calendar,
font or graphics item crosses this worker boundary.

Queued completion signals carry a unique request token. The view checks token
identity and the captured layout generation before applying results. Event
geometry, preview, scale, calendar and grouping changes invalidate older work;
empty replacement/removal also invalidates it. One active worker coalesces newer
requests. Stale completion redispatches through the current empty/grouped/sync/
async selection; stale errors cannot trigger an old fallback. Current errors use
fresh synchronous measurements. Dependency tests guard these extracted boundaries.

Accepted lane history is GUI-owned and scoped separately to standard layout,
each tag band and All events. Frozen snapshots cross the layout-worker boundary.
Packing uses saved lore-date anchors (stable ID ties) independently of visual
collision starts. Each interval takes one row below the deepest earlier
intersecting interval, or row zero without such predecessors. This longest-path
recurrence minimizes rows under chronological precedence, in O(n squared) time
and O(n) storage. A chain can require more rows than unconstrained overlap depth.
Current member heights shrink automatically; accepted history cannot override
chronology. Both worker and GUI paths use this same canonical calculation.
Histories are published after successful scene application; stale worker
callbacks cannot publish them. Grouped passes stage history until the full pass
succeeds. Empty timelines purge history; ordinary refreshes keep surviving IDs.

## Dependency direction

```text
src/app → src/gui → src/commands → src/services → src/core
```

Keep dependencies moving in this direction. `AppCoordinator` is the facade for
cross-feature orchestration.

## Strangler migration guardrails

The following transitional modules are established choke points:

- `src/app/map_handler.py`
- `src/services/worker.py`
- `src/app/connection_manager.py`
- `src/app/main_window.py`
- `src/services/db_service.py`

Do not add a new feature responsibility to them. Bug fixes and small
modifications to existing responsibilities remain appropriate. New capabilities
belong in capability-specific controllers, coordinators, services, repositories,
or domain models. In particular, prefer the relevant repository/service to a new
feature-specific `DatabaseService` method; do not make a new `DatabaseWorker`
slot or `ConnectionManager` signal connection the default home for new work; and
do not add feature logic to `MainWindow`.

For substantial work in a choke point, first consider extracting the touched
capability and retaining a delegating compatibility method. Prefer explicit,
narrow dependencies such as `SomeCoordinator(repository, navigation,
command_executor)` instead of passing `MainWindow` or another large application
object into a feature component. Do not introduce a dependency-injection
framework.

```text
UI
  -> feature-specific controller/coordinator
  -> application/domain service
  -> repository/domain model
```

Qt threading and signal plumbing are infrastructure concerns, not feature
boundaries. This is a strangler migration: choke points may temporarily remain
facades, extracted components can initially be invoked through them, and new
behavior should increasingly bypass them. Existing code does not need to be
reorganized immediately; move old behavior when that capability is next
substantially modified.

The first production extraction follows this pattern for raster management:
`MapHandler` retains its existing public raster API as a compatibility facade,
while `RasterController` owns raster rendering, editing, temporal state, and
command intent. Shared marker and layer-tree synchronization remains in
`MapHandler`; dependencies flow only from the facade to the raster controller.

## Mutation flow

```text
Widget signal
  → EditorCoordinator
  → BaseCommand
  → CommandCoordinator
  → DatabaseWorker.run_command()
  → BaseCommand.execute(db_service)
```

Widgets render snapshots and emit intent. They do not execute SQL, perform
business mutations, or own service objects.

Temporal entity saves use the stateless `TemporalEntityDraftService` to compare
copied draft snapshots and prepare patches and baseline metadata. It returns
`NoChanges`, `ChoiceRequired` or `PreparedSave`; it has no Qt, command or storage
dependencies. The widget owns dialogs, a local preparation guard and a copied
`PendingTemporalSubmission`, while `BaseEditorMixin` owns revisions and dirty
state. Context and draft comparisons are checked after modal choices and before
submission. The existing coordinator correlates results; the widget installs the
transaction-built checkpoint before releasing save guards or restarting autosave.
Neither preparation nor acknowledgement replaces newer live form values.

## Thread ownership

`DatabaseService` belongs to the database worker thread. Never access it from
the Qt main thread, including for allegedly read-only convenience queries.

Use queued delivery:

- `Qt.ConnectionType.QueuedConnection`
- `QMetaObject.invokeMethod(..., QueuedConnection)`

Pass serializable snapshots such as dictionaries across thread boundaries. Do
not pass live commands, database connections, widgets, or other thread-owned
objects.

### Persistence connection contracts

`DatabaseService.require_connection()` returns an already-open SQLite connection
only on the thread that opened it. Disconnected or foreign-thread access raises
`RuntimeError`; it never opens a database. CLI and webserver operations open their
own services before requesting a connection. `get_connection()` retains lazy
opening for existing callers and checks ownership before returning the connection.

Private `_connection` access belongs only in `DatabaseService` and repository
internals. An AST regression guard covers all production layers, including aliases
and reflective access. Raw connections remain deliberate inputs to persistence
services such as search, tag filtering and Longform; they must not cross threads.

`AuthoredRelationService` owns authored relation endpoint validation, protected
type policy, creation/update preparation and exact undo restoration. It receives
a relation repository and narrow entity/event lookup callbacks; `DatabaseService`
keeps delegating compatibility methods and its existing lazy connection behavior.
Commands bind the service's repositories to their worker-owned
`require_connection()` result. The service opens no connection and begins no
transaction: repository writes join the command/import owner's transaction, or
own a standalone transaction through the existing repository context manager.

Forward relation creation, edits, reversal and redo require canonical UUIDs for
every supplied endpoint and verify that the entity/event exists. IDs are rejected,
never normalized. Consequently, history that references existing objects with
noncanonical IDs can fail forward replay without rewriting its serialized state.
Undo restores its captured source, target, type and attributes without applying
forward canonical validation, preserving relation identity and creation time.
SQLite endpoint-existence constraints still apply to restoration. Commands retain
identity allocation, stale-edit checks, snapshots and serialization; generated
wikilink mentions keep their separate repository reconciliation path. The existing
dependency-direction tests enforce the service/facade/command responsibility seam.

Longform mutation helpers leave commit and rollback to their caller. Commands use
the `BaseCommand` transaction; CLI indexing/export and worker indexing explicitly
own service transactions. Nested operations join an existing transaction rather
than committing it. Read metadata through `longform_builder.get_longform_meta()`;
the canonical source is `attributes._longform`, not a separate structure table.

Longform commands capture their complete document metadata on the worker immediately
before their first successful execution. The serialized `metadata_before` snapshot
distinguishes absent metadata, empty dictionaries, and original container presence.
Undo restores that snapshot while preserving other documents and unrelated current
attributes; redo retains the original undo target. Older history without a snapshot
falls back to the recorded `old_meta` and cannot recover fields never recorded.

`ensure_fresh_view()` never commits, rolls back, or checkpoints an active transaction.
Its owner controls when the snapshot ends. Idle calls may perform a best-effort WAL
checkpoint; subsequent reads naturally see newly committed data.

### Analysis Suite

Deterministic validation and temporal analysis execute on the database worker.
Each request carries job and world IDs; consumers reject superseded output. A
typed failure signal restores controls on every terminal path.

AI analysis first captures a deep, serializable snapshot on the database
worker, including the world ID, timestamp, explicit scope, preset, and selected
categories. A dedicated AI `QThread` reconstructs core objects and makes model
calls without database or widget access. Cancellation uses a thread-safe token.
Late results are accepted only while both job and world IDs remain current.

Structured responses use `json.loads`, schema and enum checks, candidate-ID
validation, and supplied-evidence-ID validation. One malformed response can
receive one repair request. Reports and dismissals remain in the GUI session;
they never enter world storage or `QSettings`.

Relation visibility is centralized in `src/core/temporal_window.py`. The
relation dialog, resolver, analyzer, and validator use that evaluator so
instant, dynamic, open, and invalid interval semantics cannot drift.

## Coordinators

- `AppCoordinator` coordinates cross-feature work.
- `EditorCoordinator` turns editor intent into commands.
- `DataCoordinator` distributes loaded snapshots.
- `NavigationCoordinator` resolves links and selections.
- `TimeCoordinator` synchronizes playhead-dependent views.
- `ImportCoordinator`, `BackupCoordinator`, and `FastInjectCoordinator` own
  their respective workflows.

## Temporal assertions and projections

`src/core/temporal_expression.py` defines schema version 1. An event's
`attributes._temporal_v2` contains `schema`, `expression`, and optionally
`end_expression` for a separately asserted duration endpoint. An event can
also have a positive `lore_duration` with no asserted end date. Expressions
retain calendar identity,
supplied components, precision, qualification, original text, and explicit
outer bounds. Additional `claims` and `constraints` records survive edits and
exports; competing claims are not merged into an occurrence range. The
canonical `expression` drives state; claims remain separate evidence.

`lore_date` is a compatibility/layout projection when this metadata is present.
With `end_expression`, `EventRepository` projects `lore_duration` from the two
representative positions; otherwise a positive `lore_duration` is the authored
duration. The repository regenerates temporal coordinates on writes, while
`event_temporal_service` and `move_expression` preserve precision during moves.
The worker's calendar load calls `calendar_context_service.ensure_active_calendar`
before publishing a converter configuration. Worlds without an active calendar
get a persisted Gregorian default; UI code must never mint a temporary calendar
ID for authoring. A storage failure leaves calendar initialization unavailable
and emits an error instead of publishing an unsavable identity.
Absence of metadata alone selects legacy exact semantics. Invalid metadata
must produce a diagnostic or a rejected write, never silent exact fallback.

Relations and map layers use `attributes.temporal`, with `schema: 1`,
`behavior`, and `start`/`end` or occurrence `at` boundaries. Each boundary is
one of `{"expression": ...}`, `{"exact": ...}`, `{"status": "open"}`,
`{"status": "unknown"}`, `{"binding": "source_event"}`, or
`{"anchor": {"anchor_id": "event:<uuid>", "offset_days": 0}}`.
The compatibility reader still supports legacy `valid_*` fields and flags.

`resolve_temporal_window().status_at()` is the shared truth evaluator. Its
four statuses are definite, possible, inactive, and indeterminate. Consumers
must choose an explicit policy: the state resolver applies only definite
payloads and retains possible effects; graph snapshots carry their status;
map rendering keeps uncertain layers visible with a cue. Unknown boundaries
must not be converted to open boundaries or falsehood. Intervals are
half-open, while legacy equal-bound occurrences retain instant semantics.

`resolve_event_anchors` preserves identity across queries. `overlap_status`
recognizes shared handovers and explicit chronological order.
`TemporalConstraint` supports `before`, `after`, and `same_as`, with optional
nonnegative `min_offset_days` and stable IDs for newly written rules.
`chronology_service` gathers rules from all event metadata, projects direct
incoming and outgoing orderings, and validates the whole graph. Validation
contracts shared transitions, detects cycles, and propagates hard date bounds
with explicit open endpoints. `ApplyChronologyCommand` revalidates and updates
all touched events atomically; `UpdateEventCommand` validates changed dates.
Existing invalid rules remain visible without blocking unrelated saves.
The event editor offers separate **Chronology...** and **Date evidence...** actions.
This is a bounded validation system, not a probabilistic world solver.

Analysis checks role exclusivity only when a relation explicitly has
`attributes.exclusive: true`; it groups competing sources by target and role.
Certain overlap is critical, possible overlap is a warning, and a shared
handover is not a conflict. Partial lifespan dates are informational rather
than fabricated exact ages.

`GraphDataService` applies `GraphTemporalMode` before deriving connected nodes.
The data coordinator sends playhead/mode snapshots over a queued signal to
the worker. Widgets consume evaluated snapshots; they only control the reveal
policy. Incremental edge updates freeze layout when node identities are
unchanged, retaining pan, zoom, and selection. Timeline future/past cues use
evidence bounds. Temporal rendering follows one pipeline (KRT-163):

```text
Saved timing -> EventTimingDefinition -> canonical resolution
             -> present_event / TemporalPresentation -> geometry -> painter
```

`src/core/event_timing/presentation.py` owns the immutable rendering contract and
occurrence classification. Original precision, qualification and explicit-limit
provenance travel with detached endpoint snapshots through reference chains and
resolution serialization. Numeric and authored records use the same builder;
there are no alternate legacy renderers or forwarding APIs. Standalone inputs
normalize through the canonical resolver, while accepted world projections reuse
their resolution. Bounded immutable presentation caching keys complete input facts
and calendar configuration; snapshot definition/calendar checks reject stale views.

Ordinary items prepare presentation on Event/calendar changes. Painting, zoom,
hit regions and lane geometry consume this model without solving or reclassifying
time. Collapsed groups, recurring circles, Entity Timeline captions, authoring
previews and navigation use the same classification. Numeric instants and
asserted/calculated day-and-finer dates receive precise marks, while month/year
precision and explicit uncertainty retain windows/halos/caps. The mathematical
precision intervals remain unchanged. Possible/certain presence and authored
duration remain separate; a representative coordinate never becomes evidence.
The Timeline retains its single mark/span row and its lane packer reserves its
painted extents. Recurrence placement, clustering and zoom visibility are unchanged.

No existing numeric date is automatically reinterpreted. The optional legacy
precision review assistant, EDTF export, and derived database indexes are not
included. Ordinary JSON export retains the complete semantic attributes.

Before deleting an event, the command checks persisted temporal dependencies
on the worker thread. A failed preflight returns a serializable dependency
snapshot; the main-thread coordinator presents it and can submit a confirmed
retry. The retry checks the dependencies again before deleting. References
outside attached relations remain unresolved rather than becoming unbounded;
undo restores the event anchor. See [temporal acceptance](temporal-acceptance.md).

## Settings configuration

`SettingsCoordinator` owns the modeless Settings Center, detached drafts,
conflicts and persistence acknowledgements. Widgets render snapshots and emit
intents. The main menu bar has one direct Settings action; immediate contextual
controls use the GUI intent bus and the same coordinator adapters.

`settings_registry` defines stable IDs, scopes, defaults, validation, search
aliases and reset eligibility. `LocalSettingsAdapter` owns the canonical
QSettings preference allowlist and OS credential migration. Workspace resets
are scheduled for startup so ordinary shutdown cannot overwrite their result.

`SettingsSnapshotWorker` is a feature endpoint on the existing database thread.
Its provider is called only there; explicitly queued signals carry detached
values and the database/request identity. `SettingsRepository` owns the
versioned `system_meta.world_preferences` record and exact metadata restoration.
Migration provenance remains present through preference resets.

One `ApplyWorldSettingsCommand` applies a world patch through normal command
execution and its transaction boundary. It checks the originating database and
expected values before mutation, and serializes exact prior values for undo.
Local preferences, credentials and world changes have separate acknowledgements;
only failed groups stay pending. Runtime AI/theme/indexing caches derive from
committed snapshots. Index rebuilding remains an explicit operation.

## UI rules

- Use `StyleHelper` and `ThemeManager`; do not hardcode widget colours.
- Use runtime-recoloured SVG icons through `icon_loader.py`.
- Declare Qt signals with `Signal`.
- Use fully qualified Qt enum names.
- Guard delayed widget access during teardown with `shiboken6.isValid`.

### Interface Help

Feature constructors attach semantic inspection metadata with the GUI-local
`declare_inspection` helper. `HelpSurfaceBindings` connects those declarations,
associated form labels, default actions and overflow equivalents to
`HelpContextRegistry`. This registration is independent of ordinary F1 context
precedence. The application-layer `HelpInspectionController` resolves native
targets and loads validated canonical excerpts through `HelpBundleService`;
widgets do not load documentation or infer meaning from displayed labels.

The build-only `docs/help-inspection.json` inventory supplies canonical targets
and source-review fingerprints. `src/core/help_inspection_inventory.py` checks
declarations and review drift without Qt, database or worker dependencies.

### Workspace shell

The production `src/app/main_window.py` owns one central `WorkspaceShell`.
Project, Entity, Event, Map, Timeline, Graph, Longform, Analysis, AI Search, and
History remain their original feature-widget instances and are registered as
semantic panels. The shell provides exactly four generic destinations: Left,
Center, Right, and Bottom.

Application code reveals panels through `workspace.show_panel(panel_id)` and
must not infer a panel's current physical zone. Workspace persistence is the
explicit versioned panel/order/visibility/size structure in
`src/gui/workspace/layout_state.py`; outer window geometry is stored
separately.


## Event timing

`src/core/event_timing/` owns schema-2 endpoint definitions, exact difference
constraints, calendar translations, joint queries and detached projections.
Derivation cycles and constraint infeasibility are separate diagnostics. The
retained joint model supports observing Map/Relation windows without turning
those windows into evidence about Event dates.

`src/services/event_timing/` captures worker-owned snapshots and prepares pure
change plans. Its database-thread adapter registers completed plans and checks
content fingerprints at application. `EventTimingCoordinator` runs cancellable
calculation outside the database transaction, presents cascades, and rejects stale
world/job results. Existing command dispatch and history overlap guards remain in
use. No timing feature slot is added to DatabaseWorker.

`ApplyEventTimingPlanCommand` verifies the registered intent, delegates the root
command, and writes all compatibility projections atomically. Undo restores exact
snapshots; redo verifies its expected inputs. Repositories persist supplied
projections and do not independently recalculate Event expressions. Nullable
coordinates represent unresolved placement; authored definitions remain evidence.
The immutable `TemporalResolutionContext` carries a shared solved generation to
presentation consumers, including serialized exact branches for cache reuse.

## Neighboring-region creation

`AppCoordinator.bind_neighbor_regions()` composes `NeighborRegionCoordinator`
using explicit view/control ports, context-aware object command factories and
the existing submission signal. The coordinator owns the source/date snapshot,
retained outline, preview and save acknowledgement. It participates in
`MapEditTransitionCoordinator`; `TimeCoordinator` consumes an injected playhead
guard. Widgets render supplied stages and emit intents; geometry subtraction stays
in `core.region_cut`.

```text
Feature actions / drawing controls
  -> NeighborRegionCoordinator -> cut_region(drawn outline, source snapshot)
  -> CreateNeighborRegionCommand (or object + region CompositeCommand)
  -> existing CommandCoordinator / DatabaseWorker command dispatch
  -> worker-owned repositories and persistent undo history
```

`CreateNeighborRegionCommand` specializes marker creation, checking its source
inside the first-save transaction. New object + region creation uses the existing
atomic composite. The saved region is independent: redo restores its exact saved
shape rather than recomputing against a later source. No new slot or feature
responsibility is added to the database worker, map handler or main window.

## Temporal Entity World Context

Entity World Context is a read-only projection. The builder retains legacy
All history defaults; explicit date-scoped calls use EntityContextProjectionService,
fresh TemporalManager resolution, and the pure shared relation temporal policy.
Graph's existing evaluator remains a compatibility facade. Date eligibility is
applied before neighborhood traversal, counts and limits. Facts retain canonical
relation identity, source Events, uncertainty and boundary evidence; private
candidate values are filtered before serialization. Projection budgets remove
whole facts together with their provenance.

AuthoringContextCoordinator owns the shared session-only Entity mode, accepted
viewing-time refreshes and stale-request rejection. The existing database-worker
slot delegates its read transaction to the feature reader. GenerationWorker's
preparation path runs context, RAG and spatial lookups off the GUI thread. An
immutable prepared-generation record freezes final messages for explicit generation
from preview, including date-policy inputs and disclosed blocks. No projection is
persisted and these operations do not enter world command history.

## Asynchronous desktop semantic indexing

`WorkerSemanticIndexService` delegates desktop indexing to a lazily created
`SemanticIndexTask` with database-worker affinity. Preparation reads at most 32
records per queued step. `SearchIndexStorage` shares deterministic text building,
hash checks and vector persistence with the synchronous `SearchService` APIs.
A single inference executor owns its embedding provider and receives detached
text batches. Provider construction and dimension discovery also run there.
Queued replies return vectors to the database worker, which validates content
and commits accepted results in a short transaction. Inference holds no database
transaction or connection.

Automatic saves retain the existing debounce and submit identities by type in
one request. Pending identities are deduplicated. Rebuild scans use keyset pages;
saved-object updates run before subsequent rebuild pages. Unchanged or deleted
records are skipped, while changed records are retried with current text.
Settings refresh, world initialization and database cleanup cancel the old task,
including replies for a reopened database path. Cleanup invalidates callbacks
and retires the executor without waiting on the GUI or database thread. Existing
provider timeouts and Windows subprocess isolation remain in effect.

Queues live only for the current session. Reopening a world requires an explicit
rebuild to finish abandoned work. Existing progress counters update Settings;
background progress does not replace foreground status-bar messages. Cancellation
has a distinct session-scoped lifecycle signal and releases rebuild controls.
Automated responsiveness tests hold inference blocked while real queued detail
loads and serialized save commands finish. Native UI acceptance is recorded
separately from these tests.

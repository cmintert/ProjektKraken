# Architecture

Kraken has five layers. Each layer may use only the layers to its right:

```text
src/app → src/gui → src/commands → src/services → src/core
```

Tests enforce this direction.

| Layer | What it does |
| --- | --- |
| `app` | Starts the application and connects features through coordinators |
| `gui` | Shows data and reports what the user wants to do |
| `commands` | Makes one change that can be undone |
| `services` | Reads and writes data and does slow work |
| `core` | Defines events, entities, dates, maps and their rules |

## How an edit is saved

```text
Widget signal
  → EditorCoordinator
  → command
  → CommandCoordinator
  → DatabaseWorker.run_command()
  → command.execute(db_service)
```

Widgets never run SQL or business rules. They show a snapshot of the data and send a
signal when the user does something. See [Commands and history](commands-and-history.md).

## Threads

The database belongs to one worker thread. Never use `DatabaseService` from the main
thread, not even to read.

- Send work between threads with queued Qt signals.
- Pass plain data, such as dictionaries. Don't pass widgets, commands or connections.
- Expect late answers. Results carry an identity, so a view can ignore an answer that
  belongs to another world or an older request.

Slow calculations, such as timeline layout, AI requests and search indexing, run on
their own workers. They receive copies of the data.

## Errors and logs

A failed load reports an error. It never sends an empty result, because a view couldn't
tell that from an empty world. A failed command returns a failed `CommandResult` and
leaves the history unchanged.

Start Kraken with `--diagnostics` for a detailed log. Never log credentials, prompts or
the author's text. Log IDs, counts and error types instead.

## Coordinators

A coordinator owns one workflow across several widgets and services.

- `AppCoordinator` connects the features.
- `EditorCoordinator` turns edits into commands.
- `DataCoordinator` hands loaded data to the views.
- `NavigationCoordinator` follows links and selections.
- `TimeCoordinator` keeps the views at the same date.

## How time works

An event stores what the author knows about its date: the parts that are known, how
certain they are and any limits. The position on the timeline is calculated from that.
It is for display and never counts as evidence.

An event can follow another event. When a date changes, Kraken calculates all affected
dates first, shows them to the author and saves them together.

Relations, map shapes and entity values can each apply to a period. All views use the
same rules from `src/core` to decide whether something applies at a date. The answer can
also be "possibly" or "unknown". Don't turn those into yes or no.

## Relations

One relation is one saved fact with a direction, such as *Ada governs Greywick*. Both
objects show it, each with its own wording. Kraken doesn't save a second relation for
the way back. The saved type gives the relation its meaning. A world can change the
wording without changing the type.

## Maps

Maps hold markers, paths, regions and raster layers. Shapes can change at a date. A map
can contain detail maps, and Kraken converts positions between them. Geometry rules are
in `src/core`. Drawing is in `src/gui`.

## Optional parts

Kraken works offline. Two optional parts use other programs:

- **Text generation and semantic search** use local models. Generated text is a draft
  until the author accepts it.
- **Assistant access** lets an AI assistant on the same computer work with the open
  world through MCP. The user switches it on and chooses what it may do.

## Where new code goes

Put a new feature in its own coordinator, service or repository. Five older modules
already do too much, so don't add features to them:

- `src/app/map_handler.py`
- `src/app/connection_manager.py`
- `src/app/main_window.py`
- `src/services/worker.py`
- `src/services/db_service.py`

Small fixes there are fine. For a larger change, move the affected part out first.

## Interface code

- Take colours from `StyleHelper` and `ThemeManager`. Don't hardcode them.
- Load icons through `icon_loader.py`, which recolours them for the theme.
- Write Qt enums in full, for example `Qt.ConnectionType.QueuedConnection`.
- Give each new control a Help explanation with `declare_inspection`. See
  [Documentation](documentation.md).

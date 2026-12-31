# Projekt Kraken

**A free worldbuilding app for worlds that change over time.**

<img src="docs/_static/readme/border-follows-army.gif" width="560" alt="Kraken playing a small test world. An army marches down a river to the coast, the kingdom's border grows in three steps behind it, and the date and the kingdom's description change along the way.">

<sub>Real app footage, rearranged for small screens.</sub>

Pick a date and Kraken shows your world as it was then: who ruled, where the
border ran, what the city was like. Move the timeline and the map, the facts and
the descriptions change with it.

It is for worldbuilders and game masters whose settings have a history, and for
writers who need to keep one straight.

- Your world is a folder on your own computer. No account, no subscription.
- Dates can be exact, approximate or uncertain, in your own calendar.
- Export to Markdown for Obsidian whenever you want.

[**Download for Windows**](https://github.com/cmintert/ProjektKraken/releases) ·
[**Getting started**](docs/user/getting-started.md) ·
[**User manual**](docs/user/index.md) ·
[**Bluesky**](https://bsky.app/profile/projektkraken.bsky.social)

**Before you download:** this is a beta, so keep backups. The ZIP is about 590 MB.
The app is not signed, so Windows may ask you to confirm that you want to run it.
There is no Mac or Linux package yet.

Kraken is made by one person. The code is written with AI assistance. The AI
features inside the app are optional.

## What makes Kraken different?

### Time is part of your information

Events have dates, durations, and relationships. Dates can be precise,
approximate, or uncertain.

An event's start or end can follow another event with a day or calendar offset.
Review the resulting date changes before applying them together. Dependency
trails on the timeline help you follow connected events.

Move through the timeline to examine your project at different points in time.
Keep track of developments without treating every piece of information as
permanently true.

### People, places, and relationships change

A character changes allegiance. An organization gains influence. A city changes
hands.

Kraken lets you record these developments, connect them to events, and examine
the information relevant to a particular date.

Maps can also represent different geographical states across time.

World Context shows saved connections and historical description changes with
their timing and sources. Inspect the state at the playhead, its history up to
that date, or all recorded history.

### Chronology and narrative structure are separate

The order in which events happen isn't necessarily the order in which you tell
them.

Group events into parallel storylines or arcs using tags in the timeline.
Arrange written material in the [Longform editor](docs/user/longform.md) without
changing the underlying chronology.

Explore connections through the graph, or follow individual people, locations,
and events.

### Keep your workspace suited to the task

Switch between Overview, Writing, Chronology, Cartography, Connections and
Research arrangements. Each workspace remembers its layout while preserving
your selected entry, unsaved writing and viewing time. Configuration lives in
one searchable Settings Center, with separate application and world settings.

![Kraken 0.30 with the project list on the left, a relief map of the Rhine in the middle, the event editor on the right and the timeline below](docs/_static/readme/workspace-0.30.png)

## What would you use it for?

| Use | Examples |
| --- | --- |
| **Novels & screenplays** | Character arcs, intersecting plots, flashbacks, continuity |
| **TTRPG campaigns** | Session history, factions, characters, evolving settings |
| **Worldbuilding** | Historical timelines, changing borders, cultures, relationships |
| **Historical research** | Chronologies, uncertain dates, source evidence, connected events |

These are different applications of the same idea: organizing information around
time and the connections between events.

You decide what happens and why. Kraken helps you document, structure, and
explore it. Optional AI tools can help draft descriptions for you to review;
Kraken does not simulate what happens next.

## Try it yourself

The [Northwatch tutorial](docs/user/northwatch-tutorial.md) demonstrates a changing
setting: an army moves, borders shift, and leadership changes.

To create the sample world from a source checkout, follow the
[Northwatch setup guide](docs/ux/northwatch-demo.md#recreate-the-sample-for-maintainers).

## Download

**Projekt Kraken v0.30.0 Beta 1 — Windows x64**

This checkout corresponds to `0.30.0-beta1`. See the Releases page for published
packages.

Download the [latest release](https://github.com/cmintert/ProjektKraken/releases),
extract the complete ZIP archive, and launch `ProjektKraken.exe`. Keep `_internal`
beside the executable.

No Python installation or cloud account is required. Your projects are stored
locally in portable world folders. [Optional AI features](docs/user/search-ai-and-analysis.md)
can be configured separately.

Kraken is under active development. Back up complete world folders before
upgrading. Version 0.30.0 upgrades world databases to schema 13. To return to
0.22.0 or earlier, use a compatible pre-upgrade copy. Retain the upgrade recovery
bundle and your original backup.

[Installation instructions](docs/user/getting-started.md#install-and-launch) ·
[Release notes](docs/releases/0.30.0-beta1.md) ·
[Report an issue](https://github.com/cmintert/ProjektKraken/issues)

---

**Documentation:** [User Manual](docs/user/index.md) ·
[Contextual Help](docs/user/index.md#help-while-you-work) ·
[Developer Guide](docs/developer/index.md)

For source setup and contributions, see the
[development guide](docs/developer/development.md) and
[contributing guide](docs/developer/contributing.md).
Offline tools are documented in the [CLI reference](docs/reference/cli.md).

Open source · Python / PySide6 / SQLite · [GPLv3](LICENSE)

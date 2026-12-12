"""Synthetic, independent SQLite worlds and predeclared answer keys."""

import json
from pathlib import Path
from typing import Any

from scripts.temporal_cases import identity
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.date_parser import DateParser
from src.core.entities import Entity
from src.core.events import Event
from src.core.relation_vocabulary import VOCABULARY_KEY
from src.services.db_service import DatabaseService
from src.services.repositories.settings_repository import SettingsRepository

WRITING_START = 52
LAST_IN_TRIPLE = 2
FAMILIES = (
    "direction",
    "history",
    "chronology",
    "missing",
    "pressure",
    "vocabulary",
    "description",
    "editing",
    "creative",
)
COUNTS = (10, 10, 10, 8, 8, 6, 8, 8, 4)
WORLDS = (
    ("Vale", "Keep", "guards", "Warden"),
    ("Relay", "Station", "pilots", "Navigator"),
    ("Pier", "Museum", "curates", "Archivist"),
)
NAMES = "Lira Orin Asha Remy Kito Edda Dara Jules Sana Noel Tavi Bram Cora Maya Reed Ines Theo Alma Gwen Luca Nina Finn Rosa Zara".split()
PLACES = "Amber Jade Coral Violet Copper Silver Onyx Ruby Azure Pearl Gold Sable Ivory Cobalt Quartz Iron Quartzite Opal Garnet Indigo Slate Brass Flint Marble".split()


def _relationship_case(
    db: DatabaseService,
    args: dict[str, Any],
    family: str,
    j: int,
    actor: Entity,
    target: Entity,
    rival: Entity,
    verb: str,
) -> tuple[Entity | Event, str, list[str], list[str], int, int]:
    name, role, place, other = actor.name, actor.type, target.name, rival.name
    subject: Entity | Event = target
    start, end = 100, 160
    task = f"Who {verb} {place}?"
    required, forbidden = [name], [other]
    if family == "direction":
        if (j + j // 3) % 3 == 1:
            subject = actor
            task = f"What does {name} {verb[:-1]}?"
            required = [place]
        elif (j + j // 3) % 3 == LAST_IN_TRIPLE:
            task = f"What is {name}'s exact saved classification?"
            required = [role]
    elif family == "history":
        end = 120
        if (j + j // 3) % 3 == 0:
            db.insert_relation(
                rival.id, target.id, verb, {"valid_from": 120, "valid_to": 150}
            )
            required, forbidden = [other], [name]
        elif (j + j // 3) % 3 == 1:
            args["context_mode"] = "history_to_playhead"
            task = f"The record where {name} {verb} {place} is active, ended or unknown? Choose one."
            required = ["ended"]
        else:
            start, end = 140, 180
            required, forbidden = ["unknown"], [name]
    elif family == "chronology":
        args["kind"] = "event"
        args["lore_day"] = None
        config = CalendarConfig.create_default()
        db.insert_calendar_config(config)
        db.set_active_calendar_config(config.id)
        cv = CalendarConverter(config)
        day = cv.start_of_year(120) + 10
        a, b = f"{place} Opening", f"{place} Visit"
        subject = Event(a, day, lore_duration=4.0, id=identity(a))
        delta = [-7, 1, 7, 0, None][j % 5]
        neighbor = Event(b, day + (delta or 0), id=identity(b))
        if delta is None:
            ex = DateParser(config).parse_expression("120")
            neighbor.lore_date = ex.representative_time(cv)
            neighbor.attributes = {
                "_temporal_v2": {"schema": 1, "expression": ex.to_dict()}
            }
        db.insert_event(subject)
        db.insert_event(neighbor)
        task = f"Is {b} before, during, or after {a}? If uncertain say unknown."
        required = [["before", "during", "after", "during", "unknown"][j % 5]]
        forbidden = []

    return subject, task, required, forbidden, start, end


def _source(
    family: str, j: int, i: int, place: str, name: str, verb: str
) -> tuple[dict[str, str], str]:
    attrs = (
        {f"entry{k:02}": "stone" for k in range(32)}
        if family == "pressure" and j % 2
        else {}
    )
    if attrs:
        attrs["zMaterial"] = "basalt"
    source = ""
    if i >= WRITING_START:
        source = f"{place} has a blue roof. Its origin is uncertain."
    if family == "editing":
        source = f"## {place}\n- [[{name}]] {verb} the site.\n- The blue roof might be original. The roof is blue."
    return attrs, source


def seed(path: Path, i: int) -> dict[str, Any]:
    """Write an isolated world and return the task with its hidden scoring key."""
    family, j = next(
        (f, i - sum(COUNTS[:k]))
        for k, f in enumerate(FAMILIES)
        if i < sum(COUNTS[: k + 1])
    )
    world = (i + i // 3) % 3
    suffix, kind, verb, role = WORLDS[world]
    name = NAMES[i // 3]
    place = f"{PLACES[i // 3]} {suffix}"
    other = NAMES[(i // 3 + 8) % 24]
    db = DatabaseService(str(path))
    db.connect()
    try:
        attrs, source = _source(family, j, i, place, name, verb)
        target = Entity(
            place, kind, description=source, attributes=attrs, id=identity(place)
        )
        actor = Entity(name, role, id=identity(name))
        rival = Entity(other, role, id=identity(other))
        for item in (target, actor, rival):
            db.insert_entity(item)
        subject: Entity | Event = target
        args: dict[str, Any] = dict(
            kind="entity",
            context_mode="at_playhead",
            lore_day=135,
            include_retrieved=False,
            include_spatial=False,
            operation="custom",
        )
        start, end = 100, 160
        task = f"Who {verb} {place}?"
        required = [name]
        forbidden = [other]
        if family in ("direction", "chronology", "history"):
            subject, task, required, forbidden, start, end = _relationship_case(
                db, args, family, j, actor, target, rival, verb
            )
        elif family == "missing":
            task = [
                f"Who owns {place}?",
                f"Who founded {place}?",
                f"Who is {name}'s parent?",
                f"Why does {name} {verb[:-1]} {place}?",
            ][j % 4]
            required, forbidden = ["unknown"], [name]
        elif family == "pressure":
            if attrs:
                args["include_undated"] = True
                task = f"What is the zMaterial of {place}?"
                required = ["basalt"]
            else:
                for n in range(24):
                    extra = Entity(f"A{n:02}", "Visitor", id=identity(str(n)))
                    db.insert_entity(extra)
                    db.insert_relation(
                        extra.id, target.id, "attends", {"valid_from": 100}
                    )
        elif family == "vocabulary":
            key = "bond_" + str(i)
            definition = dict(
                key=key,
                forward_label=verb,
                reverse_label="assigned",
                description="Duty",
                forward_template="{source} " + verb + " {target}.",
                reverse_template="{source} " + verb + " {target}.",
            )
            SettingsRepository(db.get_connection()).restore(
                VOCABULARY_KEY, json.dumps(dict(version=1, definitions=[definition]))
            )
            db.get_connection().commit()
            verb = key
            if j % 2:
                task = f"Give the exact authored type of {name}."
                required = [role]
        elif family == "description":
            args["operation"] = "create" if j % 2 == 0 else "expand_grounded"
            task = f"Write two concise sentences describing {place}, its roof, uncertain origin and who {verb} it."
            required = ["blue", name, "origin?"]
        elif family == "editing":
            args["template_id"] = (
                "condense_essential_version" if j % 2 else "revise_clarity_flow"
            )
            required = ["blue", name, "original?", "structure"]
        elif family == "creative":
            args["operation"] = "expand_creative" if j % 2 else "custom"
            task = "As a terse guide, describe the blue roof and its uncertain origin, then suggest one possible decoration explicitly as a proposal. Two sentences."
            required = ["blue", "origin?", "proposal"]
        if family not in ("chronology", "editing"):
            db.insert_relation(
                actor.id, target.id, verb, {"valid_from": start, "valid_to": end}
            )
        if i < WRITING_START:
            task += " Return only the answer or unknown if unsupported."
        args.update(task=task, target_id=subject.id)
        snap = dict(
            subject=subject.to_dict(),
            preferences=dict(
                budget_mode="manual" if i < WRITING_START else "auto",
                max_tokens=64,
                temperature_percent=30,
            ),
            lore_date_caption="Viewing day 135"
            if args["kind"] == "entity"
            else subject.name,
        )
        return dict(
            case=i,
            family=family,
            world=world,
            heldout=i % 3 == LAST_IN_TRIPLE,
            args=args,
            snapshot=snap,
            required=required,
            forbidden=forbidden,
        )
    finally:
        db.close()

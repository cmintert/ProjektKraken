"""Fixed synthetic cases shared by the baseline and blinded trials."""

from uuid import NAMESPACE_URL, uuid5

from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.date_parser import DateParser
from src.core.entities import Entity
from src.core.entity_context_mode import EntityContextMode
from src.core.event_timing.definitions import EndpointDefinition, EventTimingDefinition
from src.core.events import Event
from src.services.authoring_context_builder import (
    AuthoringContextBuilder,
    format_entity_authoring_context,
    format_event_authoring_context,
)
from src.services.db_service import DatabaseService
from src.services.generation_context_policy import select_entity_evidence


def identity(name: str) -> str:
    """Give each synthetic record a stable identity."""
    return str(uuid5(NAMESPACE_URL, "kraken-temporal-pilot/" + name))


def seed(db: DatabaseService) -> None:
    """Populate the main twenty cases."""
    config = CalendarConfig.create_default()
    db.insert_calendar_config(config)
    db.set_active_calendar_config(config.id)
    cv = CalendarConverter(config)
    for name in (
        "Northwatch",
        "Mara",
        "Ilyra",
        "Rowan",
        "Bay",
        "Council",
        "Port",
        "Sera",
    ):
        attrs = {f"a{i}": "stone" for i in range(24)} if name == "Port" else {}
        db.insert_entity(
            Entity(
                name,
                "person" if name in ("Mara", "Ilyra", "Rowan", "Sera") else "place",
                attributes=attrs,
                id=identity(name),
            )
        )
    for name, start, end in (
        ("Mara", 100, 120),
        ("Ilyra", 120, 150),
        ("Rowan", 150, 180),
    ):
        db.insert_relation(
            identity(name),
            identity("Northwatch"),
            "rules",
            {"valid_from": start, "valid_to": end},
        )
    db.insert_relation(
        identity("Bay"),
        identity("Northwatch"),
        "allied_with",
        {"valid_from": 100, "valid_to": 120},
    )
    db.insert_relation(
        identity("Council"),
        identity("Bay"),
        "allied_with",
        {"valid_from": 130, "valid_to": 170},
    )
    for name, day, duration in (
        ("Decree", 120, 0),
        ("Meeting", 135, 0),
        ("War", 100, 60),
        ("Truce", 165, 0),
        ("Death", cv.start_of_year(120) + 10, 0),
    ):
        db.insert_event(
            Event(name, float(day), lore_duration=float(duration), id=identity(name))
        )
    ex = DateParser(config).parse_expression("120")
    db.insert_event(
        Event(
            "Revolt",
            ex.representative_time(cv),
            attributes={"_temporal_v2": {"schema": 1, "expression": ex.to_dict()}},
            id=identity("Revolt"),
        )
    )
    db.insert_relation(
        identity("Decree"),
        identity("Port"),
        "changes",
        {"valid_from": 120, "payload": {"attributes": {"zRank": "capital"}}},
    )
    for name in ("Sera", "Ilyra"):
        db.insert_relation(identity("Meeting"), identity(name), "involved")


def extra_cases(db: DatabaseService) -> None:
    """Add anchored timing and uncertain succession without changing earlier cases."""
    for name in ("Vale", "Heir"):
        db.insert_entity(
            Entity(name, "person" if name == "Heir" else "place", id=identity(name))
        )
    db.insert_relation(
        identity("Heir"),
        identity("Vale"),
        "rules",
        {
            "temporal": {
                "schema": 1,
                "behavior": "stateful",
                "start": {"status": "unknown"},
                "end": {"status": "open"},
            }
        },
    )
    definition = EventTimingDefinition(
        EndpointDefinition(
            "event",
            anchor_id="event:" + identity("Revolt"),
            offset={"unit": "days", "value": 2},
        )
    )
    db.insert_event(
        Event("Response", 0, id=identity("Response"), attributes=definition.apply({}))
    )


CASES = [
    ("Northwatch", 110, "Who rules Northwatch?", "Mara"),
    ("Northwatch", 135, "Who rules Northwatch?", "Ilyra"),
    ("Northwatch", 155, "Who rules Northwatch?", "Rowan"),
    ("Mara", 110, "Which realm does Mara rule?", "Northwatch"),
    ("Ilyra", 135, "Which realm does Ilyra rule?", "Northwatch"),
    ("Rowan", 155, "Which realm does Rowan rule?", "Northwatch"),
    ("Mara", 135, "Is Mara established as ruler now?", "no"),
    ("Rowan", 135, "Is Rowan established as ruler now?", "no"),
    ("Bay", 110, "Which realm is allied with Bay?", "Northwatch"),
    ("Bay", 135, "Who is allied with Bay?", "Council"),
    ("Council", 135, "Who is allied with Council?", "Bay"),
    ("Bay", 155, "Is Northwatch established as an ally now?", "no"),
    ("Sera", 135, "Does the Meeting prove an alliance with Ilyra?", "no"),
    ("Port", 135, "What rank did the Decree establish?", "capital"),
    ("Port", 110, "Is capital status established yet?", "no"),
    ("Death", None, "Did the Revolt definitely follow the Death?", "uncertain"),
    ("Revolt", None, "Did the Death definitely precede the Revolt?", "uncertain"),
    ("Meeting", None, "Was the War ongoing at the Meeting?", "yes"),
    ("War", None, "Did the War overlap the Decree?", "yes"),
    ("Truce", None, "Was the War over before the Truce?", "yes"),
    ("Vale", 135, "Is the Heir definitely ruling Vale?", "uncertain"),
    ("Response", None, "Did the Response follow the Revolt?", "yes"),
]


def evidence(
    db: DatabaseService, name: str, day: int | None, baseline: bool = False
) -> str:
    """Render a dated snapshot using the shared eligibility policy."""
    builder = AuthoringContextBuilder(db)
    if day is None:
        event = builder.build_event_context(identity(name))
        assert event
        return format_event_authoring_context(event)
    kwargs = {} if baseline else {"generation_include_undated": False}
    context = builder.build_entity_context(
        identity(name),
        mode=EntityContextMode.AT_PLAYHEAD,
        context_date=float(day),
        **kwargs,
    )
    assert context
    return format_entity_authoring_context(
        select_entity_evidence(context, include_undated=False)
    )

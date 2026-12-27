"""An Event gives an exact date only when its timing really names one."""

from fractions import Fraction

import pytest

from src.core.calendar import CalendarConfig, CalendarConverter, YearVariant
from src.core.event_timing.exact import exact_event_date
from src.core.event_timing.solver import resolve_world
from src.core.events import Event
from src.core.temporal_expression import (
    TemporalExpression,
    TemporalPrecision,
    TemporalQualifier,
)

pytestmark = pytest.mark.ci_fast

CALENDAR = CalendarConfig.create_default()
CONVERTER = CalendarConverter(CALENDAR)
MARCH_12 = CONVERTER.start_of_day(1218, 3, 12)


def _expression(precision: str, qualifier: str = "asserted", **parts):
    return TemporalExpression(
        calendar_id=CALENDAR.id,
        year=1218,
        precision=TemporalPrecision(precision),
        qualifier=TemporalQualifier(qualifier),
        **parts,
    ).to_dict()


def _day(qualifier: str = "asserted", **parts):
    return _expression("day", qualifier, month=3, day=12, **parts)


def _event(identity: str, start: dict, **timing) -> Event:
    timing = {"start": start, "end_mode": "none", **timing}
    return Event(
        id=identity,
        name=identity,
        lore_date=None,
        attributes={"_temporal_v2": {"schema": 2, "timing": timing}},
    )


def _manual(expression: dict) -> dict:
    return {"kind": "manual", "expression": expression}


def _follows(source: str, days: float = 0.0, endpoint: str = "start") -> dict:
    return {
        "kind": "event",
        "anchor_id": f"event:{source}",
        "endpoint": endpoint,
        "offset": {"unit": "days", "value": days},
    }


def _resolve(*events: Event):
    return resolve_world(list(events), CONVERTER)


@pytest.mark.parametrize(
    ("precision", "parts", "seconds"),
    [
        ("day", {}, 0),
        ("hour", {"hour": 10}, 36000),
        ("minute", {"hour": 10, "minute": 30}, 37800),
        ("second", {"hour": 10, "minute": 30, "second": 45}, 37845),
    ],
)
def test_a_named_day_or_finer_takes_effect_at_its_start(precision, parts, seconds):
    expression = _expression(precision, month=3, day=12, **parts)
    result = exact_event_date(_resolve(_event("treaty", _manual(expression))), "treaty")
    assert result.reason == ""
    assert result.date == pytest.approx(MARCH_12 + seconds / 86400, abs=1e-9)


@pytest.mark.parametrize("instant", [444570.4380208333, -12.25, 0.0])
def test_a_stored_instant_is_accepted_unchanged(instant):
    event = _event("treaty", {"kind": "manual", "instant": instant})
    assert exact_event_date(_resolve(event), "treaty").date == instant


@pytest.mark.parametrize(
    ("expression", "words"),
    [
        (_expression("year"), "does not name a day"),
        (_expression("month", month=3), "does not name a day"),
        (_day("approximate"), "approximate"),
        (_day("uncertain"), "uncertain"),
        (_day("approximate_uncertain"), "uncertain"),
        (_day("estimated"), "estimated"),
        (_day(explicit_outer_start=MARCH_12 - 3), "limits"),
    ],
)
def test_vague_dates_are_refused_with_a_reason(expression, words):
    result = exact_event_date(_resolve(_event("treaty", _manual(expression))), "treaty")
    assert result.date is None
    assert words in result.reason


def test_a_range_narrowed_by_chronology_is_refused():
    battle = _event("battle", {"kind": "manual", "instant": MARCH_12 + 0.5})
    treaty = _event("treaty", _manual(_day()))
    treaty.attributes["_temporal_v2"]["constraints"] = [
        {
            "anchor_a": "event:treaty",
            "relation": "after",
            "anchor_b": "event:battle",
        }
    ]
    result = exact_event_date(_resolve(battle, treaty), "treaty")
    assert result.date is None
    assert "Chronology" in result.reason


def test_an_end_that_does_not_exist_is_refused():
    event = _event("treaty", _manual(_day()))
    result = exact_event_date(_resolve(event), "treaty", "end")
    assert result.date is None
    assert "no authored end" in result.reason


def test_an_unknown_event_is_refused():
    assert exact_event_date(_resolve(), "gone").reason


def test_duration_and_followers_resolve_through_the_chain():
    war = _event("war", _manual(_day()), end_mode="duration", duration_days=2.0)
    treaty = _event("treaty", _follows("war", 0.5, "end"))
    feast = _event("feast", _follows("treaty", -1.0))
    resolution = _resolve(war, treaty, feast)

    assert exact_event_date(resolution, "war", "end").date == MARCH_12 + 2
    assert exact_event_date(resolution, "treaty").date == MARCH_12 + 2.5
    assert exact_event_date(resolution, "feast").date == MARCH_12 + 1.5


def test_a_follower_of_a_vague_date_is_refused():
    war = _event("war", _manual(_expression("year")))
    treaty = _event("treaty", _follows("war", 1.0))
    assert (
        "does not name a day"
        in exact_event_date(_resolve(war, treaty), "treaty").reason
    )


def test_the_offset_is_added_in_whole_seconds():
    event = _event("treaty", _manual(_day()))
    offset = 2 * 86400 + 3 * 3600 + 5
    result = exact_event_date(_resolve(event), "treaty", offset_seconds=offset)
    assert result.date == float(Fraction(int(MARCH_12)) + Fraction(offset, 86400))
    earlier = exact_event_date(_resolve(event), "treaty", offset_seconds=-1)
    assert earlier.date == pytest.approx(MARCH_12 - 1 / 86400, abs=1e-9)


def test_a_repeating_event_resolves_to_its_own_date():
    event = _event("feast", _manual(_day()))
    event.attributes["_recurrence"] = {
        "schema": 1,
        "frequency": "days",
        "interval": 7,
    }
    assert exact_event_date(_resolve(event), "feast").date == MARCH_12


def test_a_date_outside_the_supported_range_is_refused():
    event = _event("end", {"kind": "manual", "instant": 1e12})
    result = exact_event_date(_resolve(event), "end", offset_seconds=10**9)
    assert "range" in result.reason


def test_seconds_that_cannot_be_stored_are_refused():
    event = _event("far", {"kind": "manual", "instant": 5e11})
    result = exact_event_date(_resolve(event), "far", offset_seconds=2)
    assert result.date is None
    assert "Seconds" in result.reason


def test_reading_a_date_leaves_the_event_untouched():
    event = _event("treaty", _manual(_day("uncertain")))
    before = event.to_dict()
    exact_event_date(_resolve(event), "treaty")
    assert event.to_dict() == before


@pytest.mark.parametrize("bad", [1.5, True, "1"])
def test_only_whole_second_offsets_are_accepted(bad):
    with pytest.raises(ValueError):
        exact_event_date(_resolve(), "treaty", offset_seconds=bad)


def _constrained(event: Event, relation: str, other: str) -> Event:
    event.attributes["_temporal_v2"]["constraints"] = [
        {
            "anchor_a": f"event:{event.id}",
            "relation": relation,
            "anchor_b": f"event:{other}",
        }
    ]
    return event


@pytest.mark.parametrize(
    ("expression", "words"),
    [
        (_expression("year"), "does not name a day"),
        (_day("uncertain"), "uncertain"),
        (_day(explicit_outer_start=MARCH_12 - 3), "limits"),
        (_day(), "Chronology"),
    ],
)
def test_sharing_a_date_with_an_instant_does_not_make_it_exact(expression, words):
    battle = _event("battle", {"kind": "manual", "instant": MARCH_12 + 0.5})
    treaty = _constrained(_event("treaty", _manual(expression)), "same_as", "battle")
    resolution = _resolve(battle, treaty)
    assert resolution.endpoints["event:treaty"].ranges

    result = exact_event_date(resolution, "treaty")

    assert result.date is None
    assert words in result.reason


def test_rounding_in_the_calendar_date_counts_against_the_half_second():
    expression = TemporalExpression(
        calendar_id=CALENDAR.id,
        year=300_000_000,
        month=3,
        day=12,
        hour=10,
        minute=21,
        precision=TemporalPrecision.MINUTE,
    ).to_dict()

    result = exact_event_date(_resolve(_event("far", _manual(expression))), "far")

    assert result.date is None
    assert "Seconds" in result.reason


@pytest.mark.parametrize(
    "offset",
    [
        {"unit": "days", "value": 0.5},
        {
            "unit": "compound",
            "direction": 1,
            "years": 1,
            "months": 2,
            "days": 0.25,
            "calendar_id": CALENDAR.id,
        },
    ],
)
def test_followers_of_a_timed_date_keep_the_time_and_offset(offset):
    expression = _expression("minute", month=3, day=12, hour=10, minute=30)
    war = _event("war", _manual(expression))
    treaty = _event("treaty", {**_follows("war"), "offset": offset})

    result = exact_event_date(_resolve(war, treaty), "treaty")

    day = MARCH_12 if offset["unit"] == "days" else CONVERTER.start_of_day(1219, 5, 12)
    assert result.reason == ""
    assert result.date == pytest.approx(
        day + 37800 / 86400 + (0.5 if offset["unit"] == "days" else 0.25),
        abs=1e-9,
    )


@pytest.mark.parametrize("subject", ["treaty", "feast"])
@pytest.mark.parametrize(
    ("year", "gap_days"),
    [
        (1218, 1e-10),
        (1218, 2.0**-30),
        (1218, 1 / 86400),
        (300_000_000, 2.0**-16),
    ],
)
def test_even_a_tiny_chronology_gap_narrows_the_date(year, gap_days, subject):
    midnight = CONVERTER.start_of_day(year, 3, 12)
    expression = TemporalExpression(
        calendar_id=CALENDAR.id, year=year, month=3, day=12
    ).to_dict()
    battle = _event("battle", {"kind": "manual", "instant": midnight})
    treaty = _event("treaty", _manual(expression))
    treaty.attributes["_temporal_v2"]["constraints"] = [
        {
            "anchor_a": "event:treaty",
            "relation": "after",
            "anchor_b": "event:battle",
            "min_offset_days": gap_days,
        }
    ]
    feast = _event("feast", _follows("treaty"))

    result = exact_event_date(_resolve(battle, treaty, feast), subject)

    assert result.date is None
    assert "Chronology" in result.reason


def test_a_chronology_rule_that_hides_an_impossible_offset_is_refused():
    calendar = CalendarConfig.create_default()
    calendar.year_variants = [YearVariant(year=1219, months=calendar.months[:11])]
    converter = CalendarConverter(calendar)
    new_year = converter.start_of_day(1219, 1, 1)
    eve = TemporalExpression(
        calendar_id=calendar.id, year=1218, month=12, day=31
    ).to_dict()
    war = _event("war", _manual(eve))
    truce = _event("truce", _follows("war", 0.5))
    truce.attributes["_temporal_v2"]["constraints"] = [
        {
            "anchor_a": "event:truce",
            "relation": "after",
            "anchor_b": "event:bell",
        }
    ]
    bell = _event("bell", {"kind": "manual", "instant": new_year})
    a_year_on = {
        "unit": "years",
        "value": 1,
        "calendar_id": calendar.id,
    }
    treaty = _event("treaty", {**_follows("truce"), "offset": a_year_on})
    resolution = resolve_world([war, truce, bell, treaty], converter)
    assert resolution.endpoints["event:treaty"].error is None

    result = exact_event_date(resolution, "treaty")

    assert result.date is None
    assert "Chronology" in result.reason


def test_rounding_onto_a_day_with_a_valid_offset_does_not_raise():
    year = 3_000_000
    calendar = CalendarConfig.create_default()
    calendar.year_variants = [YearVariant(year=year + 1, months=calendar.months[:11])]
    converter = CalendarConverter(calendar)
    eve = int(converter.start_of_day(year, 12, 31))
    # A time whose stored number is a little later than the authored time.
    second = next(
        s
        for s in range(43201, 43300)
        if Fraction(eve + s / 86400) > eve + Fraction(s, 86400)
    )
    expression = TemporalExpression(
        calendar_id=calendar.id,
        year=year,
        month=12,
        day=31,
        hour=second // 3600,
        minute=second // 60 % 60,
        second=second % 60,
        precision=TemporalPrecision.SECOND,
    ).to_dict()
    # The stored start plus this lands on midnight; the authored time falls short.
    to_midnight = eve + 1 - (eve + second / 86400)
    a_year_on = {"unit": "years", "value": 1, "calendar_id": calendar.id}
    war = _event("war", _manual(expression))
    truce = _event("truce", _follows("war", to_midnight))
    treaty = _event("treaty", {**_follows("truce"), "offset": a_year_on})
    resolution = resolve_world([war, truce, treaty], converter)
    assert resolution.endpoints["event:treaty"].error is None

    result = exact_event_date(resolution, "treaty")

    assert result.date is None
    assert "offset cannot be applied" in result.reason

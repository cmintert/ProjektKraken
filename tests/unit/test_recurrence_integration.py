"""Verify ordinary Event persistence, date drafts and compact marker projection."""

from copy import deepcopy
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu
from shiboken6 import isValid

from src.commands.event_commands import CreateEventCommand, UpdateEventCommand
from src.core.calendar import (
    CalendarConfig,
    CalendarConverter,
    MonthDefinition,
    WeekDefinition,
    YearVariant,
)
from src.core.events import Event
from src.core.recurrence import (
    RECURRENCE_ATTRIBUTE,
    RecurrenceRule,
    occurrences_in_window,
)
from src.core.theme_manager import ThemeManager
from src.gui.widgets.event_editor import EventEditorWidget
from src.gui.widgets.timeline import TimelineWidget
from src.gui.widgets.timeline.recurrence_strip import _ViewportQuery
from src.services import recurrence_presentation_service
from src.services.event_recurrence_service import validate_recurrence_change
from src.services.recurrence_presentation_service import project_recurrence

pytestmark = pytest.mark.ci_fast


def series(frequency="days", **settings):
    return Event(
        "Festival",
        0.0,
        description="A three-day celebration.",
        attributes={
            RECURRENCE_ATTRIBUTE: RecurrenceRule(
                frequency=frequency, **settings
            ).to_dict()
        },
    )


@pytest.fixture
def editor(qtbot, monkeypatch):
    from src.gui.widgets.gallery_widget import GalleryWidget

    monkeypatch.setattr(GalleryWidget, "set_owner", lambda *_args: None)
    widget = EventEditorWidget()
    qtbot.addWidget(widget)
    return widget


def test_command_roundtrip_undo_and_content_preservation(db_service):
    event = series(interval=40, direction="both")
    command = CreateEventCommand(event.to_dict())
    assert command.execute(db_service).success
    assert len(db_service.get_all_events()) == 1
    update = UpdateEventCommand(
        event.id,
        {
            "description": "Updated prose",
            "attributes": {"new": 2},
            "__preserve_timing": True,
        },
    )
    assert update.execute(db_service).success
    saved = db_service.get_event(event.id)
    assert (
        saved.attributes[RECURRENCE_ATTRIBUTE] == event.attributes[RECURRENCE_ATTRIBUTE]
    )
    replay = UpdateEventCommand.from_dict(update.to_dict())
    assert replay.update_data == update.update_data
    update.undo(db_service)
    assert db_service.get_event(event.id).description == event.description
    assert update.execute(db_service).success
    assert len(db_service.get_all_events()) == 1


def test_invalid_schedule_is_atomic_and_unknown_version_survives_prose(db_service):
    event = series()
    db_service.insert_event(event)
    invalid = deepcopy(event.attributes)
    invalid[RECURRENCE_ATTRIBUTE]["interval"] = 0
    result = UpdateEventCommand(
        event.id, {"name": "Changed", "attributes": invalid}
    ).execute(db_service)
    assert not result.success
    assert db_service.get_event(event.id).to_dict() == event.to_dict()
    event.attributes[RECURRENCE_ATTRIBUTE] = {"schema": 500, "future": {"rule": 4}}
    db_service.insert_event(event)
    assert (
        UpdateEventCommand(event.id, {"description": "Still editable"})
        .execute(db_service)
        .success
    )
    assert db_service.get_event(event.id).attributes == event.attributes


def test_unresolved_calendar_does_not_block_unrelated_content():
    event = series("years", calendar_id="missing")
    validate_recurrence_change(event, replace(event, description="changed"), None)
    with pytest.raises(ValueError, match="calendar"):
        validate_recurrence_change(None, event, None)


def test_editor_autosave_does_not_apply_schedule(editor):
    editor.load_event(series(interval=40))
    editor.recurrence_widget.interval.setValue(80)
    assert editor.has_unsaved_temporal_changes()
    assert editor.btn_save.isEnabled()
    editor.desc_edit.set_wiki_text("New description")
    requests = []
    editor.save_requested.connect(requests.append)
    editor._on_autosave()
    assert requests[-1]["__preserve_timing"]
    assert RECURRENCE_ATTRIBUTE not in requests[-1].get("attributes", {})
    editor.finish_save(requests[-1]["__editor_revision"], True)
    assert editor.recurrence_widget.interval.value() == 80
    assert editor.has_unsaved_temporal_changes()
    assert editor.has_unsaved_changes()
    editor._on_save()
    assert requests[-1]["attributes"][RECURRENCE_ATTRIBUTE]["interval"] == 80


def test_recurrence_ack_keeps_newer_draft(editor):
    event = series(interval=40)
    editor.load_event(event)
    editor.recurrence_widget.interval.setValue(80)
    requests = []
    editor.save_requested.connect(requests.append)
    editor._on_save()
    editor.recurrence_widget.interval.setValue(120)
    snapshot = {**event.to_dict(), **requests[-1]}
    editor.mark_temporal_saved(snapshot)
    editor.finish_save(requests[-1]["__editor_revision"], True)
    assert editor.recurrence_widget.interval.value() == 120
    assert editor.has_unsaved_temporal_changes()


def test_disable_keeps_authored_date(editor):
    editor.load_event(series())
    editor.recurrence_widget.enabled.setChecked(False)
    requests = []
    editor.save_requested.connect(requests.append)
    editor._on_save()
    assert RECURRENCE_ATTRIBUTE not in requests[-1]["attributes"]
    assert requests[-1]["lore_date"] == 0


def test_same_event_hydration_keeps_recurrence_draft_and_discard_restores(editor):
    event = series(interval=40)
    editor.load_event(event)
    editor.recurrence_widget.interval.setValue(80)
    editor.load_event(event)
    assert editor.recurrence_widget.interval.value() == 80
    editor.discard_requested.connect(lambda _identity: editor.load_event(event))
    editor._on_discard()
    assert editor.recurrence_widget.interval.value() == 40
    assert not editor.has_unsaved_temporal_changes()


def test_annual_semantic_zoom_and_unresolved_projection():
    converter = CalendarConverter(CalendarConfig.create_default())
    event = series("years", calendar_id=converter._config.id)
    assert project_recurrence(
        event, converter, 0, 1000, 365, year_or_closer=True
    ).occurrences
    assert not project_recurrence(
        event, converter, 0, 1000, 3650, year_or_closer=False
    ).occurrences
    assert project_recurrence(event, None, 0, 1000, 3650, year_or_closer=False).error


@pytest.mark.parametrize(
    ("week_length", "interval", "step", "visible"),
    [(7, 1, 7, True), (7, 1, 30, False), (3, 1, 7, False), (10, 3, 30, True)],
)
def test_weekly_zoom_uses_configured_week(week_length, interval, step, visible):
    config = CalendarConfig.create_default()
    names = [str(i) for i in range(week_length)]
    config.week = WeekDefinition(names, names)
    converter = CalendarConverter(config)
    event = series("weeks", calendar_id=config.id, interval=interval, weekdays=(0,))
    page = project_recurrence(event, converter, 0, 100, step, year_or_closer=True)
    assert not page.error
    assert bool(page.occurrences) is visible


@pytest.mark.parametrize(
    ("month_lengths", "frequency", "interval", "step", "year_or_closer", "visible"),
    [
        ((10,) * 12, "months", 1, 30, True, False),
        ((20, 180, 20, 180), "months", 1, 91, True, True),
        ((10,) * 12, "years", 1, 91, True, True),
        ((10,) * 12, "years", 1, 365, True, True),
        ((10,) * 12, "years", 1, 3650, False, False),
        ((40,) * 10, "years", 1, 91, True, True),
        ((40,) * 10, "years", 1, 365, True, True),
        ((40,) * 10, "years", 1, 3650, False, False),
        ((40,) * 10, "years", 10, 3650, False, True),
        ((40,) * 10, "years", 91, 36500, False, True),
    ],
)
def test_calendar_month_and_year_zoom(
    month_lengths, frequency, interval, step, year_or_closer, visible
):
    config = CalendarConfig.create_default()
    config.months = [
        MonthDefinition(f"Month {i}", str(i), days)
        for i, days in enumerate(month_lengths, start=1)
    ]
    config.leap_year_rules = []
    converter = CalendarConverter(config)
    event = series(frequency, calendar_id=config.id, interval=interval)
    page = project_recurrence(
        event, converter, 0, 4500, step, year_or_closer=year_or_closer
    )
    assert not page.error
    assert bool(page.occurrences) is visible


def test_fractional_elapsed_day_zoom_needs_no_calendar():
    event = series(interval=0.5)
    assert project_recurrence(
        event, None, 0, 3, 1 / 24, year_or_closer=True
    ).occurrences
    assert not project_recurrence(event, None, 0, 3, 1, year_or_closer=True).occurrences


def test_strip_only_and_incremental_toggle(qtbot):
    widget = TimelineWidget()
    qtbot.addWidget(widget)
    widget.resize(900, 400)
    widget.show()
    recurring, riot = series(interval=40, direction="both"), Event("Riot", 4)
    widget.set_events([recurring, riot])
    assert [e.id for e in widget.view.events] == [riot.id]
    assert recurring.id not in widget.view._event_items
    widget.view.recurrence_strip.refresh()
    assert widget.view.recurrence_strip.projections[0].occurrences
    ordinary = replace(recurring, attributes={})
    widget.apply_event_effects(
        [
            {
                "object_type": "event",
                "operation": "upsert",
                "object_id": ordinary.id,
                "snapshot": ordinary.to_dict(),
                "relations_changed": False,
            }
        ]
    )
    assert ordinary.id in widget.view._event_items
    assert not widget.view._recurring_events


def test_strip_clusters_select_source_without_mutating_time(qtbot):
    widget = TimelineWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 400)
    widget.show()
    event = series(interval=1)
    widget.set_events([event])
    widget.view._apply_zoom(4)
    widget.view.center_on_date(0)
    strip = widget.view.recurrence_strip
    strip.refresh()
    assert strip._buttons
    strip.set_selected_event(None)
    assert not any(button.isChecked() for button in strip._buttons)
    before = widget.view.get_playhead_time()
    selected = []
    widget.event_selected.connect(selected.append)
    strip._buttons[0].click()
    menu = strip._menu
    assert menu is not None

    qtbot.keyClick(menu, Qt.Key.Key_Down)
    qtbot.keyClick(menu, Qt.Key.Key_Return)
    assert selected == [event.id]
    assert widget.view.get_playhead_time() == before
    assert event.to_dict() == series(interval=1).to_dict() | {
        "id": event.id,
        "created_at": event.created_at,
        "modified_at": event.modified_at,
    }


@pytest.mark.parametrize("occurrence_count", [1, 2])
def test_marker_menu_selects_once_for_single_or_cluster(qtbot, occurrence_count):
    """Single markers select on opening; clusters select on choosing a row."""
    widget = TimelineWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 400)
    widget.show()
    event = series(interval=1)
    widget.set_events([event])
    widget.view._apply_zoom(4)
    widget.view.center_on_date(0)
    strip = widget.view.recurrence_strip
    strip.refresh()
    query = _ViewportQuery(strip._generation, None, 0, 3, 1, True)
    projection = query.project(event)
    selected = []
    strip.event_selected.connect(selected.append)
    rows = [(projection, f"Occurrence {i}") for i in range(occurrence_count)]
    strip._open_cluster(strip._buttons[0], rows, query)
    assert selected == ([event.id] if occurrence_count == 1 else [])
    menu = strip._menu
    assert menu is not None
    qtbot.keyClick(menu, Qt.Key.Key_Down)
    qtbot.keyClick(menu, Qt.Key.Key_Return)
    assert selected == [event.id]


@pytest.fixture
def paged_strip(qapp, qtbot, monkeypatch, request):
    def small_page(event, converter, start, end, *, cursor=None):
        cursors.append((event.id, cursor))
        return occurrences_in_window(
            event, converter, start, end, limit=2, cursor=cursor
        )

    cursors = []
    monkeypatch.setattr(
        recurrence_presentation_service, "occurrences_in_window", small_page
    )
    width, theme = getattr(request, "param", (760, "dark_mode"))
    ThemeManager().set_theme(theme, persist=False)
    widget = TimelineWidget()
    qtbot.addWidget(widget)
    widget.resize(width, 400)
    widget.show()
    qtbot.waitExposed(widget)
    qapp.processEvents()
    strip = widget.view.recurrence_strip
    festival = series(interval=1)
    market = replace(series(interval=2), name="Market")
    # Keep a stable viewport and place chosen clusters independently of font metrics.
    strip.set_events((festival, market))
    strip._timer.stop()
    # These synthetic clusters have a fixed layout. Tests trigger rebuilds explicitly.
    strip._timer.blockSignals(True)
    strip.setGeometry(
        0, widget.view.RULER_HEIGHT, widget.view.viewport().width(), strip.HEIGHT
    )
    query = _ViewportQuery(strip._generation, None, 0, 4, 1, True)
    rows = [
        (query.project(festival), "More occurrences…"),
        (query.project(market), "More occurrences…"),
    ]
    for fraction in (0.15, 0.45, 0.8):
        strip._add_cluster(fraction * strip.width(), rows, query)
    strip.show()
    qapp.processEvents()
    strip._timer.stop()
    return strip, festival, market, cursors


@pytest.mark.parametrize(
    "paged_strip", [(760, "dark_mode"), (360, "light_mode")], indirect=True
)
@pytest.mark.parametrize(("marker_index", "keyboard"), [(0, False), (1, True)])
def test_pagination_keeps_origin_and_source(
    qapp, qtbot, monkeypatch, paged_strip, marker_index, keyboard
):
    strip, festival, market, cursors = paged_strip
    marker = strip._buttons[marker_index]
    popup_positions = []
    popup = QMenu.popup

    def record_popup(menu, point):
        popup_positions.append(point == marker.mapToGlobal(marker.rect().bottomLeft()))
        popup(menu, point)

    monkeypatch.setattr(QMenu, "popup", record_popup)
    selections = []
    strip.event_selected.connect(selections.append)
    before = strip.view.get_playhead_time()
    if keyboard:
        marker.setFocus()
        qtbot.keyClick(marker, Qt.Key.Key_Space)
    else:
        qtbot.mouseClick(marker, Qt.MouseButton.LeftButton)
    if keyboard:
        qapp.processEvents()
    menu = strip._menu
    assert menu is not None
    action = menu.actions()[marker_index]
    if keyboard:
        menu.setActiveAction(action)
        qtbot.keyClick(menu, Qt.Key.Key_Return)
    else:
        qtbot.mouseClick(
            menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center()
        )
    qtbot.waitUntil(lambda: strip._menu is not None and strip._menu is not menu)
    qapp.processEvents()
    assert popup_positions == [True, True]
    event = market if keyboard else festival
    assert cursors[-1] == (event.id, 2)
    assert selections == []
    menu = strip._menu
    assert menu is not None
    if not keyboard:
        more = menu.actions()[-1]
        assert "More occurrences…" in more.text()
        menu.setActiveAction(more)
        qtbot.keyClick(menu, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: strip._menu is not None and strip._menu is not menu)
        qapp.processEvents()
        assert cursors[-1] == (event.id, 4)
        assert popup_positions == [True, True, True]
    assert selections == []
    terminal = strip._menu
    assert terminal is not None
    row, description = terminal.actions()
    assert row.text().startswith(event.name)
    assert not description.isEnabled()
    terminal.setActiveAction(row)
    qtbot.keyClick(terminal, Qt.Key.Key_Return)
    assert selections == [event.id]
    assert strip.view.get_playhead_time() == before


@pytest.mark.parametrize(
    "paged_strip", [(760, "dark_mode"), (360, "light_mode")], indirect=True
)
def test_escape_dismisses_marker_menu_and_keeps_keyboard_origin(
    qapp, qtbot, paged_strip
):
    strip, _, _, cursors = paged_strip
    marker = strip._buttons[1]
    strip.window().activateWindow()
    marker.setFocus()
    qapp.processEvents()
    assert strip.window().focusWidget() is marker
    qtbot.keyClick(marker, Qt.Key.Key_Space)
    qapp.processEvents()
    menu = strip._menu
    assert menu is not None and menu.isVisible()
    qtbot.keyClick(menu, Qt.Key.Key_Down)
    assert menu.activeAction() is menu.actions()[0]
    qtbot.keyClick(menu, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert strip._menu is None
    assert strip.window().focusWidget() is marker
    assert all(cursor is None for _, cursor in cursors)


@pytest.mark.parametrize("queued", [False, True])
@pytest.mark.parametrize("change", ["refresh", "events", "another marker"])
def test_marker_menu_expires_when_its_context_changes(
    qapp, qtbot, paged_strip, queued, change
):
    strip, festival, _, cursors = paged_strip
    strip._buttons[0].click()
    qapp.processEvents()
    menu = strip._menu
    assert menu is not None
    if queued:
        menu.actions()[0].trigger()
    if change == "refresh":
        strip.refresh()
    elif change == "events":
        strip.set_events((festival,))
    else:
        strip._buttons[1].click()
    current_menu = strip._menu
    qtbot.waitUntil(lambda: not isValid(menu))
    qapp.processEvents()
    if change != "another marker":
        assert strip._menu is None
    assert (current_menu is not None) is (change == "another marker")
    assert current_menu is not menu
    assert all(cursor is None for _, cursor in cursors)


def test_empty_terminal_page_closes_menu_without_selection(qtbot, paged_strip):
    strip, _, market, cursors = paged_strip
    query = _ViewportQuery(strip._generation, None, 0, 2, 1, True)
    projection = query.project(market)
    strip._add_cluster(180, [(projection, "More occurrences…")], query)
    selected = []
    strip.event_selected.connect(selected.append)
    strip._buttons[-1].click()
    menu = strip._menu
    assert menu is not None
    menu.actions()[0].trigger()
    qtbot.waitUntil(lambda: cursors[-1] == (market.id, 2))
    assert strip._menu is None
    assert selected == []


def test_scheduled_viewport_refresh_closes_open_marker_menu(qtbot, paged_strip):
    strip, _, _, _ = paged_strip
    strip._buttons[0].click()
    assert strip._menu is not None
    strip._timer.stop()
    strip._timer.blockSignals(False)
    window = strip.window()
    with qtbot.waitSignal(strip._timer.timeout):
        window.resize(window.width() - 20, window.height())
    assert strip._menu is None


def test_custom_week_and_variant_skip():
    config = CalendarConfig.create_default()
    config.week = WeekDefinition(["A", "B", "C"], ["A", "B", "C"])
    config.year_variants = [
        YearVariant(year=2, months=[MonthDefinition("Only", "O", 10)])
    ]
    converter = CalendarConverter(config)
    anchor = converter.start_of_day(1, 2, 12)
    event = replace(series("years", calendar_id=config.id), lore_date=anchor)
    page = occurrences_in_window(event, converter, anchor, converter.start_of_year(4))
    assert [converter.from_float(o.start).year for o in page.occurrences] == [1, 3]
    weekly = series("weeks", calendar_id=config.id, weekdays=(0, 2), direction="both")
    starts = [
        o.start for o in occurrences_in_window(weekly, converter, -4, 4).occurrences
    ]
    assert starts == [-4, -3, -1, 0, 2, 3]


def test_recurrence_calendar_context_export_and_explicit_import_mapping(db_service):
    from src.services.transfer_context import export_context, prepare_calendars

    target = CalendarConfig.create_default()
    target.is_active = True
    db_service.insert_calendar_config(target)
    event = series("years", calendar_id=target.id)
    context, warnings = export_context(db_service, {"events": [event.to_dict()]})
    assert [config["id"] for config in context["calendars"]] == [target.id]
    assert not warnings
    foreign = {**target.to_dict(), "id": "source-world-calendar"}
    incoming = event.to_dict()
    incoming["attributes"] = deepcopy(event.attributes)
    incoming["attributes"][RECURRENCE_ATTRIBUTE]["calendar_id"] = foreign["id"]
    payload = {"events": [incoming]}
    errors, warnings, _decisions = prepare_calendars(
        db_service,
        payload,
        {"calendars": [foreign]},
        {"calendar_mappings": {foreign["id"]: target.id}},
    )
    assert not errors and not warnings
    assert (
        payload["events"][0]["attributes"][RECURRENCE_ATTRIBUTE]["calendar_id"]
        == target.id
    )


def test_import_rejects_invalid_supported_rule_and_retains_future_schema():
    from unittest.mock import MagicMock

    from src.services.transfer_context import native_calendar_ids
    from src.services.transfer_validation import validate_record

    event = series().to_dict()
    event["attributes"][RECURRENCE_ATTRIBUTE]["interval"] = 0
    assert validate_record("events", event, MagicMock())
    event["attributes"][RECURRENCE_ATTRIBUTE] = {"schema": 500, "calendar_id": "opaque"}
    assert not validate_record("events", event, MagicMock())
    assert not native_calendar_ids(event["attributes"])


def test_stale_schedule_save_rejected_but_prose_can_preserve_current_rule(db_service):
    event = series(interval=40)
    db_service.insert_event(event)
    old = deepcopy(event.attributes[RECURRENCE_ATTRIBUTE])
    newer = replace(
        event,
        attributes={
            RECURRENCE_ATTRIBUTE: RecurrenceRule(
                frequency="days", interval=80
            ).to_dict()
        },
    )
    db_service.insert_event(newer)
    rejected = UpdateEventCommand(
        event.id,
        {
            "attributes": event.attributes,
            "__expected_recurrence": old,
        },
    ).execute(db_service)
    assert not rejected.success and "changed" in rejected.message
    prose = UpdateEventCommand(
        event.id,
        {
            "description": "Independent writing",
            "attributes": event.attributes,
            "__preserve_timing": True,
        },
    ).execute(db_service)
    assert prose.success
    assert (
        db_service.get_event(event.id).attributes[RECURRENCE_ATTRIBUTE]["interval"]
        == 80
    )


def test_typed_bounds_include_the_whole_authored_day_and_survive_other_edits(editor):
    from src.core.temporal_expression import TemporalExpression

    converter = CalendarConverter(CalendarConfig.create_default())
    editor.set_calendar_converter(converter)
    event = replace(series(interval=1), lore_date=0.75)
    editor.load_event(event)
    widget = editor.recurrence_widget
    for key in ("earliest", "latest"):
        check, date = widget.bounds[key]
        check.setChecked(True)
        date.set_expression(
            TemporalExpression(calendar_id=converter._config.id, year=1, month=1, day=1)
        )
    data = widget.metadata()
    assert data["earliest"] == 0
    assert 0.99 < data["latest"] < 1
    saved = replace(event, attributes={RECURRENCE_ATTRIBUTE: data})
    widget.load_event(saved)
    widget.interval.setValue(2)
    assert widget.metadata()["latest"] == data["latest"]


def test_correcting_invalid_bound_keeps_save_available(editor):
    from src.core.temporal_expression import TemporalExpression, TemporalPrecision

    converter = CalendarConverter(CalendarConfig.create_default())
    editor.set_calendar_converter(converter)
    editor.load_event(series())
    check, date = editor.recurrence_widget.bounds["earliest"]
    check.setChecked(True)
    date.set_expression(
        TemporalExpression(
            calendar_id=converter._config.id, year=1, precision=TemporalPrecision.YEAR
        )
    )
    requests = []
    editor.save_requested.connect(requests.append)
    editor._on_save()
    assert not requests and editor.btn_save.isEnabled()
    date.set_expression(
        TemporalExpression(calendar_id=converter._config.id, year=1, month=1, day=1)
    )
    date.value_changed.emit(date.get_value())
    editor._on_save()
    assert len(requests) == 1

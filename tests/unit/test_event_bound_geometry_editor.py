"""Creators bind, change, detach and delete through the screens."""

import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QMessageBox

from src.app.coordinators import temporal_deletion
from src.commands.event_commands import DeleteEventCommand
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.event_binding import EventBinding, format_moment, lore_second
from src.core.events import Event
from src.gui.dialogs.event_timing_review_dialog import EventTimingReviewDialog
from src.gui.dialogs.feature_geometry_states_dialog import (
    FeatureGeometryStatesDialog,
)
from src.gui.dialogs.geometry_timing_dialog import (
    GeometryTimingDialog,
    LinkContext,
)
from src.services.geometry_link_context import link_context

pytestmark = pytest.mark.ci_fast

LINK = EventBinding("treaty", "end", 2 * 86400)


def _event(identity: str, name: str, **attributes) -> Event:
    timing = {
        "start": {"kind": "manual", "instant": 100.0},
        "end": {"kind": "manual", "instant": 110.0},
        "end_mode": "independent",
    }
    return Event(
        id=identity,
        name=name,
        lore_date=None,
        attributes={"_temporal_v2": {"schema": 2, "timing": timing}, **attributes},
    )


@pytest.fixture
def context(db_service):
    db_service.insert_event(_event("treaty", "Treaty of Northwatch"))
    db_service.insert_event(
        _event("fair", "Fair", _recurrence={"frequency": "days", "interval": 7})
    )
    return LinkContext.from_dict(json.loads(json.dumps(link_context(db_service))))


def _state(date: float, binding: EventBinding | None = None) -> dict:
    state = {"id": "state", "effective_date": date}
    if binding is not None:
        state["event_binding"] = binding.to_dict()
    return state


def _dialog(qtbot, state, context, others=()):
    dialog = GeometryTimingDialog(state, list(others), context, None)
    qtbot.addWidget(dialog)
    return dialog


def test_a_fixed_date_is_the_default_and_nothing_changed_cannot_be_saved(
    qtbot, context
):
    dialog = _dialog(qtbot, _state(5.0), context)

    assert dialog.on_date.isChecked()
    assert not dialog.save_button.isEnabled()


def test_binding_shows_the_resulting_date(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.with_event.setChecked(True)
    assert not dialog.save_button.isEnabled()

    dialog.event_picker.setCurrentIndex(dialog.event_picker.findData("treaty"))
    dialog.endpoint.setCurrentIndex(dialog.endpoint.findData("end"))
    dialog.offsets["days"].setValue(2)
    dialog.offsets["seconds"].setValue(5)

    assert dialog.save_button.isEnabled()
    assert "Lore day 112" in dialog.result_label.text()
    dialog.accept()
    assert (
        dialog.choice.binding == EventBinding("treaty", "end", 2 * 86400 + 5).to_dict()
    )
    assert (
        dialog.choice.date
        == context.date(EventBinding("treaty", "end", 2 * 86400 + 5)).date
    )


def test_the_offset_may_be_before_the_event(qtbot, context):
    dialog = _dialog(
        qtbot, _state(99.0, EventBinding("treaty", "start", -86400)), context
    )

    assert dialog.with_event.isChecked()
    assert dialog.direction.currentData() == -1
    assert dialog.offsets["days"].value() == 1
    assert not dialog.save_button.isEnabled()


def test_detaching_keeps_the_date(qtbot, context):
    dialog = _dialog(qtbot, _state(112.0, LINK), context)
    dialog.on_date.setChecked(True)

    assert not dialog.date_input.isEnabled()
    dialog.accept()
    assert (dialog.choice.date, dialog.choice.binding) == (112.0, None)


def test_a_date_already_taken_cannot_be_saved(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context, others=[112.0])
    dialog.with_event.setChecked(True)
    dialog.event_picker.setCurrentIndex(dialog.event_picker.findData("treaty"))
    dialog.endpoint.setCurrentIndex(dialog.endpoint.findData("end"))
    dialog.offsets["days"].setValue(2)

    assert not dialog.save_button.isEnabled()
    assert "already at" in dialog.result_label.text()


def test_a_repeating_event_says_which_date_is_followed(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.show()
    dialog.with_event.setChecked(True)
    assert not dialog.repeat_note.isVisible()

    dialog.event_picker.setCurrentIndex(dialog.event_picker.findData("fair"))
    assert dialog.repeat_note.isVisible()


def test_enter_on_cancel_never_saves_and_escape_closes(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.with_event.setChecked(True)
    dialog.event_picker.setCurrentIndex(dialog.event_picker.findData("treaty"))
    dialog.show()
    qtbot.waitExposed(dialog)
    cancel = dialog.buttons.button(dialog.buttons.StandardButton.Cancel)
    cancel.setFocus()

    qtbot.keyClick(cancel, Qt.Key.Key_Return)

    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.choice is None
    second = _dialog(qtbot, _state(5.0), context)
    second.show()
    qtbot.keyClick(second, Qt.Key.Key_Escape)
    assert not second.isVisible() and second.choice is None


def test_the_dialog_fits_a_narrow_window(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.with_event.setChecked(True)

    assert dialog.minimumSizeHint().width() <= 360


def test_rows_say_what_each_state_follows_and_why_it_paused(qtbot, context):
    states = [
        {**_state(112.0, LINK), "id": "linked"},
        {**_state(7.0, EventBinding("gone")), "id": "paused"},
    ]
    dialog = FeatureGeometryStatesDialog(
        "Realm", states, None, None, link_context=context
    )
    qtbot.addWidget(dialog)
    rows = [dialog.state_list.item(i).text() for i in range(3)]

    assert "Follows 2 days after the end of Treaty of Northwatch" in rows[2]
    assert "Paused" not in rows[2]
    assert "Paused: That Event is no longer available." in rows[1]
    assert dialog.minimumSizeHint().width() <= 360


def test_the_review_lists_each_border_once_with_its_states(qtbot):
    def item(state: str, outcome: str) -> dict:
        return {
            "kind": "border",
            "id": state,
            "before_text": "Lore day 1",
            "after_text": "Lore day 2",
            "border": {"marker_id": "m", "outcome": outcome, "new_order": ["A"]},
            "review": {
                "section": "Borders and paths",
                "heading": "Border of Realm — Map: North",
                "explanation": "Follows at the start of Treaty.",
            },
        }

    dialog = EventTimingReviewDialog([item("a", "moves"), item("b", "stays")])
    qtbot.addWidget(dialog)
    texts = [label.text() for label in dialog.findChildren(QLabel)]

    assert texts.count("Border of Realm — Map: North") == 1
    assert "Moves: Lore day 1 → Lore day 2" in texts
    assert "Stays: Lore day 1" in texts
    assert texts.count("New order of states:\nA") == 1
    assert dialog.cancel_button.isDefault()


@pytest.mark.parametrize("accept", [True, False])
def test_deletion_lists_borders_by_map_and_cancel_changes_nothing(
    qapp, monkeypatch, accept
):
    links = [
        {
            "map_id": "n",
            "map_name": "North",
            "name": "Realm",
            "feature_type": "region",
            "date": 3.0,
        }
    ]
    seen = []

    def choose(box):
        seen.append(box.informativeText())
        wanted = QMessageBox.ButtonRole.DestructiveRole
        if not accept:
            wanted = QMessageBox.ButtonRole.RejectRole
        chosen = next(b for b in box.buttons() if box.buttonRole(b) == wanted)
        monkeypatch.setattr(box, "clickedButton", lambda: chosen)
        return 0

    monkeypatch.setattr(QMessageBox, "exec", choose)
    command = temporal_deletion.confirm_linked_borders_deletion(
        {"linked_borders_review": links, "event_id": "e", "event_name": "Treaty"},
        None,
        None,
    )

    assert "Map: North" in seen[0] and "Border of Realm" in seen[0]
    assert "keep their dates and lose the link" in seen[0]
    if accept:
        assert isinstance(command, DeleteEventCommand) and not command.review_links
    else:
        assert command is None


def test_a_followed_state_is_not_detached_when_dates_are_unavailable(qtbot):
    dialog = _dialog(qtbot, _state(112.0, LINK), None)

    assert not dialog.with_event.isEnabled()
    assert not dialog.save_button.isEnabled()


@pytest.mark.parametrize(
    "focused",
    ["with_event", "event_picker", "endpoint", "direction", "days", "seconds"],
)
def test_enter_on_an_input_never_saves(qtbot, context, focused):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.with_event.setChecked(True)
    dialog.event_picker.setCurrentIndex(dialog.event_picker.findData("treaty"))
    dialog.show()
    dialog.activateWindow()
    widget = dialog.offsets.get(focused) or getattr(dialog, focused)
    widget.setFocus()
    qtbot.waitUntil(widget.hasFocus)

    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        qtbot.keyClick(widget, key)

    assert dialog.isVisible() and dialog.choice is None


def test_enter_in_the_date_fields_never_saves(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.date_input.set_value(9.0)
    dialog.show()
    dialog.activateWindow()
    widget = dialog.date_input.spin_year
    widget.setFocus()
    qtbot.waitUntil(widget.hasFocus)

    qtbot.keyClick(widget, Qt.Key.Key_Return)

    assert dialog.isVisible() and dialog.choice is None


def test_enter_on_save_saves(qtbot, context):
    dialog = _dialog(qtbot, _state(5.0), context)
    dialog.with_event.setChecked(True)
    dialog.event_picker.setCurrentIndex(dialog.event_picker.findData("treaty"))
    dialog.show()
    dialog.activateWindow()
    dialog.save_button.setFocus()
    qtbot.waitUntil(dialog.save_button.hasFocus)

    qtbot.keyClick(dialog.save_button, Qt.Key.Key_Return)

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.choice is not None


@pytest.mark.parametrize("far", [1.0, 1e9, 1e11, -1e11, 5e11])
def test_a_distant_date_is_shown_to_the_same_second_as_it_is_compared(far):
    converter = CalendarConverter(CalendarConfig.create_default())
    for seconds in range(1, 40):
        date = far + seconds / 86400
        of_day = lore_second(date) % 86400
        hour, remainder = divmod(of_day, 3600)
        minute, second = divmod(remainder, 60)
        text = format_moment(date, converter)
        if second:
            assert text.endswith(f"{hour:02d}:{minute:02d}:{second:02d}"), text


@pytest.mark.parametrize(
    ("date", "expected"),
    [
        (444570.0, "Lore day 444570"),
        (444570.0 + 1 / 86400, "Lore day 444570, 00:00:01"),
        (112.5, "Lore day 112, 12:00"),
        (-0.5, "Lore day -1, 12:00"),
        (1e11 + 5 / 86400, "Lore day 100000000000, 00:00:05"),
    ],
)
def test_a_date_without_a_calendar_is_shown_to_the_second(date, expected):
    of_day = lore_second(date) % 86400
    if date == 1e11 + 5 / 86400:
        # A float this far out cannot hold every second; show the one compared.
        expected = f"Lore day 100000000000, 00:00:{of_day:02d}"

    assert format_moment(date, None) == expected

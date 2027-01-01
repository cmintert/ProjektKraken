"""Edits while viewing the world at a day-precision Event must spare the baseline."""

from copy import deepcopy

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QInputDialog, QMessageBox

from src.commands.composite_command import CompositeCommand
from src.commands.temporal_entity_edit_command import TemporalEntityEditCommand
from src.commands.wiki_commands import ProcessWikiLinksCommand
from src.core.calendar import CalendarConfig, CalendarConverter
from src.core.date_parser import DateParser
from src.core.entities import Entity
from src.core.events import Event
from src.core.temporal_manager import TemporalManager
from tests.unit.test_entity_editor import editor as _editor_fixture

pytestmark = pytest.mark.ci_fast
editor = _editor_fixture


class _World:
    """One calendar, one Entity and helpers for Events on 14 March 12."""

    def __init__(self, db):
        self.db = db
        self.calendar = CalendarConfig.create_default()
        self.calendar.is_active = True
        db.insert_calendar_config(self.calendar)
        self.entity = Entity(name="Harbor", type="Location", description="Old harbor")
        db.insert_entity(self.entity)
        self.noon = self.event("Rebuilding", insert=False).lore_date

    def event(self, name, text=None, insert=True):
        text = text or f"14 {self.calendar.months[2].name} 12"
        expression = DateParser(self.calendar).parse_expression(text)
        event = Event(
            name=name,
            lore_date=expression.representative_time(CalendarConverter(self.calendar)),
            attributes={
                "_temporal_v2": {"schema": 1, "expression": expression.to_dict()}
            },
        )
        if insert:
            self.db.insert_event(event)
        return event

    def change(self, event, description, **window):
        return self.db.insert_relation(
            event.id,
            self.entity.id,
            "involved",
            {
                "valid_from_event": True,
                "payload": {"description": description},
                **window,
            },
        )

    def state(self, viewed=None, time=None):
        return (
            TemporalManager(self.db)
            .get_entity_state_at(self.entity.id, time or self.noon, viewed)
            .to_dict()
        )

    @property
    def baseline(self):
        return self.db.get_entity(self.entity.id).description


@pytest.fixture
def world(db_service):
    return _World(db_service)


def _command(request):
    return TemporalEntityEditCommand(
        request["entity_id"],
        request["lore_time"],
        request["expected"],
        request["patches"],
        request["metadata"],
        request["expected_metadata"],
        request["__save_origin"],
    )


def _show(editor, world, viewed=None):
    editor.load_entity(world.entity)
    editor.display_temporal_state(
        world.entity.id, world.state(viewed), playhead_time=world.noon
    )
    editor.set_dated_events(
        [(e.id, e.name, e.lore_date) for e in world.db.get_all_events()]
    )
    editor.autosave_manager._autosave_timer.setInterval(30)


def _type(editor, text):
    inner = editor.desc_edit.editor
    inner.moveCursor(QTextCursor.MoveOperation.End)
    inner.insertPlainText(text)


def _finish(editor, world, request):
    result = _command(request).execute(world.db)
    assert result.success, result.message
    editor.finish_temporal_save(True, result.data["temporal_entity_checkpoint"])


def _autosave(editor, world, qtbot):
    """Let the real debounce timer fire, then persist and acknowledge the save."""
    with qtbot.waitSignal(editor.temporal_save_requested) as emitted:
        pass
    request = deepcopy(emitted.args[0])
    _finish(editor, world, request)
    return request


def test_second_autosave_keeps_dated_text_off_the_baseline(
    editor, world, qtbot, monkeypatch
):
    event = world.event("Rebuilding")
    _show(editor, world)
    monkeypatch.setattr(
        QInputDialog, "getItem", lambda _p, _t, _l, items, *args: (items[0], True)
    )
    editor._start_new_description()
    first = _autosave(editor, world, qtbot)
    assert first["patches"][0]["event_id"] == event.id
    _type(editor, " rebuilt")
    _autosave(editor, world, qtbot)

    assert world.baseline == "Old harbor"
    [relation] = world.db.get_incoming_relations(world.entity.id)
    assert relation["attributes"]["payload"]["description"] == "Old harbor rebuilt"
    assert "Rebuilding" in editor.description_source_label.text()
    # The refresh that follows every save must not bring back the old text.
    viewed = editor._temporal_state["viewed_event_id"]
    editor.display_temporal_state(world.entity.id, world.state(viewed), world.noon)
    assert editor.desc_edit.get_wiki_text() == "Old harbor rebuilt"


@pytest.mark.parametrize("text", [None, "year", "approximate"])
def test_viewed_event_change_holds_only_in_that_view(world, text):
    text = {"year": "12", "approximate": "c. 12"}.get(text)
    event = world.event("Rebuilding", text)
    world.change(event, "New harbor")
    before = world.db.get_event(event.id).to_dict()
    time = event.lore_date

    plain = world.state(time=time)
    assert plain["description"] == "Old harbor"
    assert "description" in plain["ambiguous_attributes"]
    assert "viewed_event_id" not in plain

    viewed = world.state(event.id, time)
    assert viewed["description"] == "New harbor"
    assert viewed["description_source"]["event_id"] == event.id
    assert not viewed["ambiguous_attributes"]
    assert world.db.get_event(event.id).to_dict() == before
    # Another position inside the same uncertain date stays uncertain.
    assert world.state(event.id, time + 0.1)["description"] == "Old harbor"


def test_same_day_event_stays_uncertain_when_not_viewed(world):
    first, second = world.event("Rebuilding"), world.event("Fire")
    world.change(first, "New harbor")
    world.change(second, "Burnt harbor")
    assert world.state(first.id)["description"] == "New harbor"
    assert world.state(second.id)["description"] == "Burnt harbor"
    assert len(world.state(first.id)["possible_effects"]) == 1


def test_viewed_event_follows_an_exact_change_earlier_that_day(world):
    morning = Event(name="Survey", lore_date=world.noon - 0.25)
    world.db.insert_event(morning)
    world.change(morning, "Surveyed harbor")
    event = world.event("Rebuilding")
    world.change(event, "New harbor")
    assert world.state(event.id)["description"] == "New harbor"


@pytest.mark.parametrize(("days", "expected"), [(5, "New harbor"), (-5, "Old harbor")])
def test_viewed_event_respects_an_explicit_end(world, days, expected):
    event = world.event("Rebuilding")
    world.change(event, "New harbor", valid_to=world.noon + days)
    assert world.state(event.id)["description"] == expected


def test_uncertain_end_keeps_the_viewed_change_uncertain(world):
    event = world.event("Rebuilding")
    world.change(
        event,
        "New harbor",
        temporal={
            "schema": 1,
            "start": {"binding": "source_event"},
            "end": {"status": "unknown"},
        },
    )
    assert world.state(event.id)["description"] == "Old harbor"


def test_save_undo_and_history_keep_the_viewed_event(world):
    event = world.event("Rebuilding")
    world.change(event, "New harbor")
    command = TemporalEntityEditCommand(
        world.entity.id,
        world.noon,
        world.state(event.id),
        [{"field": "description", "action": "set", "value": "Stone harbor"}],
    )
    composite = CompositeCommand(
        [command, ProcessWikiLinksCommand(world.entity.id, "Stone harbor", "entity")]
    )
    result = composite.execute(world.db)
    assert result.success, result.message
    saved = result.data["temporal_entity_checkpoint"]["state"]
    assert saved["description"] == "Stone harbor"
    assert saved["viewed_event_id"] == event.id
    composite.undo(world.db)
    assert world.state(event.id)["description"] == "New harbor"
    restored = TemporalEntityEditCommand.from_dict(command.to_dict())
    assert restored.execute(world.db).success
    assert world.state(event.id)["description"] == "Stone harbor"
    assert world.baseline == "Old harbor"


def test_history_without_a_viewed_event_keeps_its_old_meaning(world):
    event = world.event("Rebuilding")
    world.change(event, "New harbor")
    data = TemporalEntityEditCommand(
        world.entity.id,
        world.noon,
        world.state(),
        [{"field": "description", "action": "set", "value": "Edited original"}],
    ).to_dict()
    assert "viewed_event_id" not in data["expected"]
    assert TemporalEntityEditCommand.from_dict(data).execute(world.db).success
    assert world.baseline == "Edited original"


def test_autosave_holds_text_that_would_replace_a_contested_baseline(
    editor, world, qtbot
):
    world.change(world.event("Rebuilding"), "New harbor")
    _show(editor, world)
    _type(editor, " edited")
    with qtbot.assertNotEmitted(editor.temporal_save_requested, wait=120):
        pass
    assert editor.has_unsaved_changes()
    assert world.baseline == "Old harbor"


@pytest.mark.parametrize("button", ["Entity baseline", "At this time", "Cancel"])
def test_manual_save_asks_where_a_contested_description_belongs(
    editor, world, qtbot, monkeypatch, button
):
    event = world.event("Rebuilding")
    world.change(event, "New harbor")
    _show(editor, world)
    _type(editor, " edited")
    editor.autosave_manager.stop_timer()
    prompts = []

    def choose(box):
        prompts.append(box.text())
        next(b for b in box.buttons() if b.text().replace("&", "") == button).click()

    monkeypatch.setattr(QMessageBox, "exec", choose)
    monkeypatch.setattr(
        QInputDialog, "getItem", lambda _p, _t, _l, items, *args: (items[0], True)
    )
    requests = []
    editor.temporal_save_requested.connect(requests.append)
    editor._on_save()
    assert prompts == ["Where should this description apply?"]
    if button == "Cancel":
        assert not requests and editor.has_unsaved_changes()
        return
    _finish(editor, world, deepcopy(requests[0]))
    if button == "Entity baseline":
        assert world.baseline == "Old harbor edited"
    else:
        assert world.baseline == "Old harbor"
        assert editor._temporal_state["description"] == "Old harbor edited"
        assert editor._temporal_state["description_source"]["event_id"] == event.id

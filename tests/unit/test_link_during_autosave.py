"""An autosave behind the open entry picker must not discard the chosen link."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from src.core.entities import Entity
from src.core.temporal_manager import TemporalManager
from tests.unit.test_dated_description_coarse_event import _command
from tests.unit.test_entity_editor import editor as _editor_fixture

pytestmark = pytest.mark.ci_fast
editor = _editor_fixture
TARGET = "550e8400-e29b-41d4-a716-446655440000"


def test_link_is_added_when_autosave_runs_while_choosing(editor, qtbot, db_service):
    entity = Entity(name="Harbor", type="Location", description="")
    db_service.insert_entity(entity)
    items = [(TARGET, "Lighthouse", "entity")]

    def show_saved_state():
        state = TemporalManager(db_service).get_entity_state_at(entity.id, 1.0)
        editor.display_temporal_state(entity.id, state.to_dict(), 1.0)
        editor.update_suggestions(items=items)

    def save(request):
        result = _command(request).execute(db_service)
        assert result.success
        editor.finish_temporal_save(True, result.data["temporal_entity_checkpoint"])
        show_saved_state()

    editor.load_entity(entity)
    show_saved_state()
    editor.temporal_save_requested.connect(save)
    editor.show()
    view = editor.desc_edit.editor
    view.setFocus()
    view.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClicks(view, "See the ")
    editor.desc_edit.action_link_entry.trigger()
    picker = editor.desc_edit.link_authoring.picker

    qtbot.waitUntil(
        lambda: db_service.get_entity(entity.id).description.startswith("See the"),
        timeout=6000,
    )
    picker.results.setCurrentRow(0)
    qtbot.mouseClick(picker.link_button, Qt.MouseButton.LeftButton)

    assert editor.desc_edit.link_authoring.picker is None
    text = editor.desc_edit.get_wiki_text()
    assert text == f"See the [[id:{TARGET}|Lighthouse]]"

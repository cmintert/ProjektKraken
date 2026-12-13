import pytest
from PySide6.QtCore import Qt, QTimer

from src.core.entities import Entity
from src.gui.widgets.entity_editor import EntityEditorWidget


@pytest.fixture
def editor(qtbot):
    from unittest.mock import MagicMock

    from PySide6.QtWidgets import QWidget

    mock_parent = QWidget()
    mock_parent.worker = MagicMock()
    widget = EntityEditorWidget(parent=mock_parent)
    qtbot.addWidget(widget)
    return widget


def _checkpoint(entity, state, lore_time=12.0):
    return {
        "entity_id": entity.id,
        "lore_time": lore_time,
        "state": {"absent_attribute_sources": {}, **state},
        "baseline_metadata": {
            "name": entity.name,
            "type": entity.type,
            "_tags": entity.attributes.get("_tags"),
            "_sheet_layout": entity.attributes.get("_sheet_layout"),
            "_summary_data": entity.attributes.get("_summary_data"),
        },
    }


def test_editor_init(editor):
    assert editor.name_edit is not None
    assert editor._content_widget.isHidden()  # Hidden until entity loaded
    assert not editor._empty_state.isHidden()  # Empty state shown on init


def test_timeline_card_width_tracks_description_editor(editor):
    assert editor.timeline_display.maximumWidth() == editor.desc_edit.maximumWidth()

    editor.desc_edit._toggle_toc()

    assert editor.timeline_display.maximumWidth() == editor.desc_edit.maximumWidth()


@pytest.mark.parametrize(
    ("entity_type", "action_label", "key", "suggested"),
    [
        ("Character", "Birth…", "birth", "Birth of Ada"),
        ("Concept", "Ordinary event…", "involved", ""),
    ],
)
def test_timeline_add_menu_emits_birth_intent_for_selected_entity(
    editor, qtbot, entity_type, action_label, key, suggested
):
    entity = Entity(name="Ada", type=entity_type)
    editor.load_entity(entity, [], [])
    editor.parentWidget().show()
    editor.show()
    editor.parentWidget().activateWindow()
    disclosure = editor._presentation.history_disclosure
    disclosure.setFocus()
    qtbot.waitUntil(disclosure.hasFocus)
    qtbot.keyClick(disclosure, Qt.Key.Key_Space)
    section = editor.linked_events_section
    button = section.empty_action
    qtbot.waitUntil(lambda: button.isVisibleTo(editor))
    assert not hasattr(editor, "timeline_container")
    assert not hasattr(editor, "timeline_checkbox")
    assert not section.add_event_button.isVisibleTo(editor)
    qtbot.keyClick(disclosure, Qt.Key.Key_Tab)
    assert button.hasFocus()
    menu = section.menu

    def choose_action():
        action = next(a for a in menu.actions() if a.text() == action_label)
        menu.setActiveAction(action)
        qtbot.keyClick(menu, Qt.Key.Key_Return)

    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, choose_action))
    button.setFocus()
    with qtbot.waitSignal(editor.lifecycle_event_requested) as signal:
        qtbot.keyClick(button, Qt.Key.Key_Space)
    assert signal.args == [entity.id, key, suggested]


def test_timeline_card_forwards_event_navigation(editor, qtbot):
    with qtbot.waitSignal(editor.navigate_to_relation) as blocker:
        editor.timeline_display.event_clicked.emit("event-1")

    assert blocker.args == ["event-1"]


def test_context_attachment_opens_gallery_tab(editor):
    editor._show_context_attachment("attachment-id")

    assert editor.inspector.get_main_tabs().currentWidget() is editor.tab_gallery


def test_load_entity(editor):
    ent = Entity(id="1", name="Test Entity", type="Character", description="Desc")
    editor.load_entity(ent)

    assert editor.name_edit.text() == "Test Entity"
    assert editor.type_edit.currentText() == "Character"
    assert editor.desc_edit.toPlainText() == "Desc"
    assert editor.isEnabled() is True


def test_temporal_state_hides_internal_attributes(editor):
    entity = Entity(id="1", name="Test Entity", type="Character")
    editor.load_entity(entity)

    editor.display_temporal_state(
        entity.id,
        {
            "entity_id": entity.id,
            "description": "Temporal description",
            "attributes": {"visible": "shown", "_internal": "preserved"},
        },
    )

    assert editor.desc_edit.get_wiki_text() == "Temporal description"
    assert editor.attribute_editor.table.rowCount() == 1
    assert editor.attribute_editor.table.item(0, 0).text() == "visible"
    assert editor.attribute_editor.get_attributes()["_internal"] == "preserved"
    assert "_internal" not in editor.sheet_builder._pairs
    assert not editor.attribute_editor.table.isColumnHidden(3)


def test_temporal_state_is_editable_and_does_not_mark_dirty_on_load(editor):
    entity = Entity(
        id="1",
        name="Grey Ford",
        type="Location",
        description="Base description",
        attributes={"controller": "Crown"},
    )
    editor.load_entity(entity)

    editor.display_temporal_state(
        entity.id,
        {
            "entity_id": entity.id,
            "description": "Ruined remains",
            "attributes": {"controller": "Northern League", "status": "Ruined"},
        },
        playhead_time=736.0,
    )

    assert editor.desc_edit.get_wiki_text() == "Ruined remains"
    assert editor.attribute_editor.get_attributes()["status"] == "Ruined"
    assert editor.name_edit.text() == "Grey Ford"
    assert editor.type_edit.currentText() == "Location"
    assert editor._is_dirty is False
    assert not editor.name_edit.isReadOnly()
    assert editor.attribute_editor.isEnabled()
    assert not editor.temporal_snapshot_banner.isHidden()
    assert editor.temporal_snapshot_label.text() == (
        "Editing the viewed date. Check the source before correcting a value."
    )
    assert editor.btn_save.text() == "Save Changes"
    assert not editor.btn_discard.isHidden()

    editor.display_temporal_state(
        entity.id,
        {
            "entity_id": entity.id,
            "description": "Earlier state",
            "attributes": {"controller": "Crown"},
        },
        playhead_time=731.0,
    )
    assert editor.desc_edit.get_wiki_text() == "Earlier state"
    assert editor.attribute_editor.get_attributes() == {"controller": "Crown"}
    assert editor._is_dirty is False

    editor.load_entity(entity)
    assert editor.desc_edit.get_wiki_text() == "Base description"
    assert editor.attribute_editor.get_attributes() == {"controller": "Crown"}
    assert editor._is_dirty is False
    assert editor.temporal_snapshot_banner.isHidden()
    assert editor.btn_save.text() == "Save Changes"
    assert not editor.btn_discard.isHidden()


def test_temporal_save_emits_field_patch_instead_of_returning_to_current(editor, qtbot):
    entity = Entity(id="1", name="Grey Ford", type="Location")
    editor.load_entity(entity)
    editor.display_temporal_state(
        entity.id,
        {
            "entity_id": entity.id,
            "description": "Ruined remains",
            "attributes": {},
            "description_source": {"kind": "baseline"},
            "attribute_sources": {},
        },
        playhead_time=12.0,
    )

    editor.desc_edit.set_wiki_text("Rebuilt harbor")
    with qtbot.waitSignal(editor.temporal_save_requested) as blocker:
        editor.btn_save.click()
    assert blocker.args[0]["patches"] == [
        {"field": "description", "action": "set", "value": "Rebuilt harbor"}
    ]
    assert blocker.args[0]["lore_time"] == 12.0


def test_temporal_save_refresh_keeps_newer_prose_and_cursor(editor, qtbot):
    """A completed save advances temporal state without replacing newer prose."""
    from PySide6.QtGui import QTextCursor

    entity = Entity(id="entity-1", name="Harbor", type="Location")
    editor.load_entity(entity)
    state = {
        "entity_id": entity.id,
        "description": "Old harbor",
        "attributes": {},
        "description_source": {"kind": "baseline"},
        "attribute_sources": {},
    }
    editor.display_temporal_state(entity.id, state, playhead_time=12.0)
    inner = editor.desc_edit.editor
    inner.moveCursor(QTextCursor.MoveOperation.End)
    inner.insertPlainText(" rebuilt")
    with qtbot.waitSignal(editor.temporal_save_requested) as request:
        editor._on_autosave()
    revision = request.args[0]["__editor_revision"]
    inner.insertPlainText(" again")
    position = inner.textCursor().position()

    editor.finish_temporal_save(
        True, _checkpoint(entity, {**state, "description": "Old harbor rebuilt"})
    )
    editor.display_temporal_state(
        entity.id,
        {**state, "description": "Old harbor rebuilt"},
        playhead_time=12.0,
    )

    assert editor.edit_revision > revision
    assert editor.has_unsaved_changes()
    assert inner.toPlainText() == "Old harbor rebuilt again"
    assert inner.textCursor().position() == position
    assert editor._temporal_state["description"] == "Old harbor rebuilt"


def test_temporal_save_refresh_does_not_rebuild_acknowledged_document(editor, qtbot):
    """The save response must preserve selection and the live undo stack."""
    from PySide6.QtGui import QTextCursor

    entity = Entity(id="entity-1", name="Harbor", type="Location")
    editor.load_entity(entity)
    state = {
        "entity_id": entity.id,
        "description": "Old harbor",
        "attributes": {},
        "description_source": {"kind": "baseline"},
        "attribute_sources": {},
    }
    editor.display_temporal_state(entity.id, state, playhead_time=12.0)
    inner = editor.desc_edit.editor
    inner.moveCursor(QTextCursor.MoveOperation.End)
    inner.insertPlainText(" rebuilt")
    with qtbot.waitSignal(editor.temporal_save_requested):
        editor._on_autosave()
    editor.finish_temporal_save(
        True, _checkpoint(entity, {**state, "description": "Old harbor rebuilt"})
    )
    cursor = inner.textCursor()
    cursor.setPosition(4)
    cursor.setPosition(9, QTextCursor.MoveMode.KeepAnchor)
    inner.setTextCursor(cursor)
    before = (cursor.anchor(), cursor.position())
    assert inner._history.can_undo()

    editor.display_temporal_state(
        entity.id,
        {**state, "description": "Old harbor rebuilt"},
        playhead_time=12.0,
    )

    after = inner.textCursor()
    assert (after.anchor(), after.position()) == before
    assert inner.toPlainText() == "Old harbor rebuilt"
    assert inner._history.can_undo()
    inner.undo()
    assert editor.desc_edit.get_wiki_text() == "Old harbor"
    inner.redo()
    assert editor.desc_edit.get_wiki_text() == "Old harbor rebuilt"


def test_temporal_sheet_edit_waits_for_explicit_correction(editor, qtbot):
    entity = Entity(
        id="entity-1",
        name="Harbor",
        type="Location",
        description="Base",
        attributes={"owner": "Guild", "_tags": ["coast"]},
    )
    editor.load_entity(entity)
    editor.display_temporal_state(
        entity.id,
        {
            "entity_id": entity.id,
            "description": "Occupied",
            "attributes": {"owner": "Army", "_tags": ["coast"]},
            "description_source": {"kind": "baseline"},
            "attribute_sources": {
                "owner": {
                    "kind": "relation",
                    "relation_id": "relation-1",
                    "event_id": "event-1",
                    "event_name": "Occupation",
                    "event_date": 10.0,
                }
            },
        },
        playhead_time=15.0,
    )
    editor.parentWidget().show()
    editor.show()
    editor.inspector.activate_section_id("sheet")
    qtbot.waitUntil(editor.sheet_builder.isVisible)
    editor.sheet_builder._pairs["owner"].value_edit.setPlainText("Navy")
    assert editor.attribute_editor.get_attributes()["owner"] == "Navy"
    history = editor.attribute_history
    assert history.review.isVisible()
    with qtbot.assertNotEmitted(editor.temporal_save_requested):
        editor._on_autosave()
    qtbot.waitUntil(history.panel.correct.isVisible, timeout=1400)
    history.panel.correct.click()
    with qtbot.waitSignal(editor.temporal_save_requested) as blocker:
        editor._on_autosave()
    assert blocker.args[0]["patches"] == [
        {"field": "attribute", "key": "owner", "action": "set", "value": "Navy"}
    ]
    assert blocker.args[0]["metadata"] == {}


def test_save_clicked(editor, qtbot):
    ent = Entity(id="1", name="Old Name", type="Generic")
    editor.load_entity(ent)

    # Change Name
    editor.name_edit.setText("New Name")

    with qtbot.waitSignal(editor.save_requested) as blocker:
        editor.btn_save.click()

    saved_data = blocker.args[0]
    assert isinstance(saved_data, dict)
    assert saved_data["name"] == "New Name"
    assert saved_data["id"] == "1"


def test_add_relation_flow(editor, qtbot, monkeypatch):
    """The detailed menu route emits the accepted modal relation request."""
    ent = Entity(id="1", name="Source", type="Generic")
    editor.load_entity(ent)

    # Mock RelationEditDialog
    from unittest.mock import MagicMock

    import src.gui.dialogs.relation_dialog

    mock_dialog = MagicMock()
    mock_dialog.exec.return_value = True
    mock_dialog.get_data.return_value = ("target_id", "caused", {})

    # Patch the class where it is defined
    monkeypatch.setattr(
        src.gui.dialogs.relation_dialog,
        "RelationEditDialog",
        lambda *args, **kwargs: mock_dialog,
    )

    menu = editor.relation_authoring._more_actions_button.menu()
    action = next(a for a in menu.actions() if a.text() == "Add detailed relation…")
    with qtbot.waitSignal(editor.add_relation_requested) as blocker:
        action.trigger()

    # Signal: source, target, type, attributes
    assert blocker.args == ["1", "target_id", "caused", {}]
    mock_dialog.exec.assert_called_once_with()
    mock_dialog.get_data.assert_called_once_with()


def test_remove_relation(editor, qtbot, monkeypatch):
    ent = Entity(id="1", name="Source", type="Generic")
    editor.load_entity(
        ent, relations=[{"id": "r1", "target_id": "t1", "rel_type": "caused"}]
    )

    # Select item
    item = editor.connections.rows[0].snapshot
    editor.connections.select_relation(item["id"])

    # Mock msgbox
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)

    with qtbot.waitSignal(editor.remove_relation_requested) as blocker:
        editor.btn_remove_rel.click()

    assert blocker.args[0] == "r1"


def test_automatic_mentions_are_read_only(editor):
    ent = Entity(id="1", name="Source", type="Generic")
    editor.load_entity(
        ent, relations=[{"id": "r1", "target_id": "t1", "rel_type": "mentions"}]
    )
    item = editor.connections.rows[0].snapshot
    editor.connections.select_relation(item["id"])
    removed = []
    updated = []
    editor.remove_relation_requested.connect(removed.append)
    editor.update_relation_requested.connect(lambda *args: updated.append(args))

    editor._update_relation_button_states()
    editor._on_remove_relation_item(item)
    editor._on_edit_relation(item)

    assert not editor.btn_remove_rel.isEnabled()
    assert not editor.btn_edit_rel.isEnabled()
    assert removed == []
    assert updated == []


def test_edit_relation_flow(editor, qtbot, monkeypatch):
    """The full editor menu route updates the selected saved relation."""
    ent = Entity(id="1", name="Source", type="Generic")
    editor.load_entity(
        ent, relations=[{"id": "r1", "target_id": "t1", "rel_type": "caused"}]
    )

    # Select item
    item = editor.connections.rows[0].snapshot
    editor.connections.select_relation(item["id"])

    # Mock RelationEditDialog
    from unittest.mock import MagicMock

    import src.gui.dialogs.relation_dialog

    mock_dialog = MagicMock()
    mock_dialog.exec.return_value = True
    mock_dialog.get_data.return_value = ("new_target", "related_to", {})

    # Patch the class
    monkeypatch.setattr(
        src.gui.dialogs.relation_dialog,
        "RelationEditDialog",
        lambda *args, **kwargs: mock_dialog,
    )

    menu = editor.relation_authoring._more_actions_button.menu()
    action = next(a for a in menu.actions() if a.text() == "Full relation editor…")
    with qtbot.waitSignal(editor.update_relation_requested) as blocker:
        action.trigger()

    # args: rel_id, target_id, new_type, attributes
    assert blocker.args == ["r1", "new_target", "related_to", {}]
    mock_dialog.exec.assert_called_once_with()
    mock_dialog.get_data.assert_called_once_with()


def test_wikilink_insertion_has_no_immediate_relation_writer(editor):
    """Wikilinks are reconciled only when the editor is saved."""
    assert not hasattr(editor, "_on_wikilink_added")
    assert not hasattr(editor.desc_edit, "link_added")


def test_sheet_builder_data_loss(editor, qtbot):
    """Test that manipulating the sheet builder updates the attribute editor and
    saves correctly.
    """
    ent = Entity(id="1", name="Test", type="Character", attributes={"Strength": 10})
    editor.load_entity(ent)

    # Verify both editors start with the value
    assert editor.attribute_editor.get_attributes()["Strength"] == 10
    assert "Strength" in editor.sheet_builder.get_attributes()
    assert editor.sheet_builder.get_attributes()["Strength"] == 10

    assert not editor.sheet_builder._pairs
    editor.parentWidget().show()
    editor.show()
    editor.inspector.activate_section_id("sheet")
    qtbot.waitUntil(editor.sheet_builder.isVisible)

    # Modify "Strength" in Sheet Builder
    strength_pair = editor.sheet_builder._pairs["Strength"]
    strength_pair.value_edit.setText("15")

    # Check if Attribute Editor is updated
    assert editor.attribute_editor.get_attributes()["Strength"] == 15

    # Simulate Save
    with qtbot.waitSignal(editor.save_requested) as blocker:
        editor.btn_save.click()

    saved_data = blocker.args[0]
    assert saved_data["attributes"]["Strength"] == 15


def test_hidden_sheet_saves_layout_and_opens_latest_record(editor, qtbot):
    editor.parentWidget().show()
    editor.show()
    editor.load_entity(Entity(name="Earlier", type="Character", attributes={"Old": 1}))
    layout = [[{"type": "header", "text": "Stats"}], [{"key": "HP", "weight": 2}]]
    entity = Entity(
        name="Latest",
        type="Character",
        attributes={"HP": 8, "Hidden": False, "_sheet_layout": layout},
    )
    editor.load_entity(entity)
    assert not editor.sheet_builder._pairs

    editor.attribute_editor.table.item(0, 1).setText("9")
    with qtbot.waitSignal(editor.save_requested) as submitted:
        editor.btn_save.click()
    attributes = submitted.args[0]["attributes"]
    assert attributes["HP"] == 9
    assert attributes["_sheet_layout"] == [*layout, ["Hidden"]]
    assert not editor.sheet_builder._pairs

    editor.inspector.activate_section_id("sheet")
    qtbot.waitUntil(editor.sheet_builder.isVisible)
    assert editor.sheet_builder.get_attributes() == {"HP": 9, "Hidden": False}
    assert editor.sheet_builder.get_layout() == attributes["_sheet_layout"]
    assert editor.sheet_builder._pairs["HP"].value_edit.updatesEnabled()


def test_playhead_refresh_reuses_unchanged_attribute_widgets(editor, qtbot):
    editor.parentWidget().show()
    editor.show()
    entity = Entity(name="Harbor", type="Location", attributes={"Ships": 1})
    editor.load_entity(entity)
    editor.inspector.activate_section_id("sheet")
    qtbot.waitUntil(editor.sheet_builder.isVisible)
    pair = editor.sheet_builder._pairs["Ships"]
    table_item = editor.attribute_editor.table.item(0, 1)
    state = {"description": "", "attributes": {"Ships": 1}}

    editor.display_temporal_state(entity.id, state, 10.0)
    editor.display_temporal_state(entity.id, state, 11.0)
    assert editor.sheet_builder._pairs["Ships"] is pair
    assert editor.attribute_editor.table.item(0, 1) is table_item
    pair.value_edit.selectAll()

    sources = {"Ships": {"kind": "relation", "event_name": "Fleet", "event_date": 12.0}}
    editor.display_temporal_state(
        entity.id, {**state, "attribute_sources": sources}, 12.0
    )
    assert editor.sheet_builder._pairs["Ships"] is pair
    assert "Fleet" in pair.toolTip()
    assert editor.attribute_editor.table.item(0, 3).text() == "Day 12"
    assert "Fleet" in editor.attribute_editor.table.item(0, 3).toolTip()

    editor.display_temporal_state(
        entity.id, {**state, "attributes": {"Ships": 2}}, 13.0
    )
    assert editor.sheet_builder._pairs["Ships"] is pair
    assert pair.value_edit.textCursor().selectedText() == "2"
    assert table_item.text() == "2"

    editor.display_temporal_state(
        entity.id, {**state, "attributes": {"Ships": True}}, 14.0
    )
    assert editor.sheet_builder._pairs["Ships"] is not pair
    assert editor.sheet_builder.get_attributes()["Ships"] is True
    assert editor.attribute_editor.get_attributes()["Ships"] is True


def _historical_fields(editor, qtbot):
    entity = Entity(
        id="harbor",
        name="Harbor",
        type="Location",
        attributes={"owner": "Guild", "flag": "white", "size": 3},
    )
    editor.load_entity(entity)
    source = {
        "kind": "relation",
        "relation_id": "r",
        "event_id": "e",
        "event_name": "Occupation",
        "event_date": 10.0,
    }
    state = {
        "entity_id": entity.id,
        "description": "",
        "attributes": {"owner": "Army", "flag": "red", "size": 3},
        "description_source": {"kind": "baseline"},
        "attribute_sources": {
            "owner": source,
            "flag": source,
            "size": {"kind": "baseline"},
        },
    }
    editor.display_temporal_state(entity.id, state, 15.0)
    editor.parentWidget().resize(880, 820)
    editor.resize(680, 780)
    editor.parentWidget().show()
    editor.show()
    editor.inspector.activate_section_id("details")
    history = editor.attribute_history
    qtbot.waitUntil(history.table.isVisible)
    return entity, state, history


def test_history_inline_typing_cancel_and_shared_event(editor, qtbot):
    from PySide6.QtWidgets import QApplication, QLineEdit

    from src.gui.widgets.attribute_history_panel import EventChoice

    _, _, history = _historical_fields(editor, qtbot)
    table = history.table
    table.setCurrentCell(0, 1)
    table.setFocus()
    qtbot.waitUntil(history.panel.isVisible)
    table.editItem(table.item(0, 1))
    field = table.findChild(QLineEdit)
    assert field
    field.selectAll()
    qtbot.keyClicks(field, "Navy")
    assert history.panel.correct.isVisible()
    assert field.text() == "Navy"
    qtbot.keyClick(field, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: history.pending == ["owner"], timeout=1500)

    def cancel():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, EventChoice)
        qtbot.keyClick(dialog, Qt.Key.Key_Escape)

    def interact(action):
        dialog = QApplication.activeModalWidget()
        try:
            action()
        finally:
            if dialog and dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(30, lambda: interact(cancel))
    history.panel.change.click()
    assert history.pending == ["owner"]

    def name():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, EventChoice)
        assert not dialog.apply.isEnabled()
        dialog.name.setText("Fleet arrives")
        dialog.apply.click()

    QTimer.singleShot(30, lambda: interact(name))
    history.panel.change.click()
    assert history.intents["owner"].event_name == "Fleet arrives"
    row = editor.attribute_editor._row_keys().index("flag")
    table.setCurrentCell(row, 1)
    table.item(row, 1).setText("blue")
    assert history.pending == ["flag"]
    with qtbot.assertNotEmitted(editor.temporal_save_requested):
        editor._on_save()

    def share():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, EventChoice)
        assert "Fleet arrives" in dialog.events.currentText()
        dialog.apply.click()

    QTimer.singleShot(30, lambda: interact(share))
    history.panel.change.click()
    assert not history.pending
    with qtbot.waitSignal(editor.temporal_save_requested) as emitted:
        editor._on_autosave()
    assert [(p["key"], p["event_name"]) for p in emitted.args[0]["patches"]] == [
        ("owner", "Fleet arrives"),
        ("flag", "Fleet arrives"),
    ]
    editor.finish_temporal_save(False)
    assert len(history.intents) == 2


def test_history_switch_surface_revert_and_acknowledge(editor, qtbot):
    from src.services.temporal_entity_draft_service import AttributeIntent

    entity, state, h = _historical_fields(editor, qtbot)
    h.table.setCurrentCell(0, 1)
    h.table.item(0, 1).setText("Navy")
    h._select(AttributeIntent("dated", event_name="Fleet"))
    editor.inspector.activate_section_id("sheet")
    qtbot.waitUntil(lambda: h.panel.parentWidget() is h.sheet._pairs["owner"])
    field = h.sheet._pairs["owner"].value_edit
    field.setPlainText("Army")
    assert not h.intents and not h.pending
    field.setPlainText("Navy")
    assert h.pending == ["owner"]
    h._select(AttributeIntent("dated", event_name="Fleet"))
    with qtbot.waitSignal(editor.temporal_save_requested):
        editor._on_save()
    field.setPlainText("Fleet command")
    state["attributes"]["owner"] = "Navy"
    state["attribute_sources"]["owner"] = {
        "kind": "relation",
        "event_date": 15.0,
        "event_id": "new",
        "event_name": "Fleet",
        "relation_id": "new-r",
    }
    assert editor.finish_temporal_save(True, _checkpoint(entity, state, 15.0))
    assert field.toPlainText() == "Fleet command"
    assert not h.intents
    with qtbot.waitSignal(editor.temporal_save_requested) as emitted:
        editor._on_autosave()
    assert emitted.args[0]["patches"] == [
        {
            "field": "attribute",
            "key": "owner",
            "action": "set",
            "value": "Fleet command",
        }
    ]


def test_history_baseline_changes_are_optional_and_reversible(editor, qtbot):
    from src.services.temporal_entity_draft_service import AttributeIntent

    _, _, h = _historical_fields(editor, qtbot)
    h.table.setCurrentCell(2, 1)
    qtbot.waitUntil(h.panel.isVisible)
    assert h.panel.summary.text() == "Editing baseline"
    assert not h.panel.correct.isVisible()
    h._select(AttributeIntent("dated", event_name="Expansion"))
    assert not editor._is_dirty
    h.table.item(2, 1).setText("4")
    assert not h.pending
    assert editor._capture_temporal_draft().intents["size"].event_name == "Expansion"
    h.table.item(2, 1).setText("3")
    assert not h.intents
    h.table.item(2, 1).setText("5")
    with qtbot.waitSignal(editor.temporal_save_requested) as emitted:
        editor._on_autosave()
    assert emitted.args[0]["patches"] == [
        {"field": "attribute", "key": "size", "action": "set", "value": 5}
    ]


def test_history_review_reaches_multiple_fields_without_changing_values(editor, qtbot):
    _, _, h = _historical_fields(editor, qtbot)
    for key, value in [("owner", "Navy"), ("flag", "blue")]:
        row = editor.attribute_editor._row_keys().index(key)
        h.table.setCurrentCell(row, 1)
        h.table.item(row, 1).setText(value)
    assert h.pending == ["owner", "flag"]
    editor.inspector.activate_section_id("overview")
    editor._on_save()
    qtbot.waitUntil(h.panel.correct.isVisible)
    assert h.key == "owner"
    h.review.click()
    assert h.key == "flag"
    h.panel.correct.click()
    assert h.pending == ["owner"]
    h.review.click()
    h.panel.correct.click()
    assert not h.pending
    assert editor.attribute_editor.get_attributes() == {
        "owner": "Navy",
        "flag": "blue",
        "size": 3,
    }
    editor._on_discard()
    assert not h.intents
    assert h.panel.isHidden()


def test_history_event_picker_uses_exact_time_and_survives_cancel(
    editor, qtbot, monkeypatch
):
    from src.gui.widgets.attribute_history_panel import EventChoice

    _, _, h = _historical_fields(editor, qtbot)
    editor.set_dated_events(
        [
            ("before", "Before", 14.999999),
            ("one", "Meeting", 15.0),
            ("two", "Meeting", 15.0),
        ]
    )
    h.table.setCurrentCell(0, 1)
    h.table.item(0, 1).setText("Navy")

    def select(dialog):
        assert dialog.events.count() == 3
        assert dialog.events.itemData(0).event_id == "one"
        assert dialog.events.itemData(1).event_id == "two"
        return dialog.events.itemData(1)

    monkeypatch.setattr(EventChoice, "choose", select)
    h.panel.change.click()
    assert h.intents["owner"].event_id == "two"
    h.panel.edit.click()
    assert h.pending == ["owner"]
    monkeypatch.setattr(EventChoice, "choose", lambda dialog: None)
    h.panel.change.click()
    assert h.pending == ["owner"]
    assert editor.attribute_editor.get_attributes()["owner"] == "Navy"


def test_history_split_sheet_and_keyboard_follow_the_active_editor(editor, qtbot):
    from PySide6.QtWidgets import QLineEdit

    _, _, h = _historical_fields(editor, qtbot)
    editor.parentWidget().activateWindow()
    editor.inspector.open_auxiliary_below("sheet")
    editor._presentation.composition.details_views.setCurrentIndex(0)
    qtbot.waitUntil(lambda: h.sheet.isVisible() and h.table.isVisible())
    pair = h.sheet._pairs["owner"]
    pair.value_edit.setFocus()
    qtbot.waitUntil(lambda: h.panel.parentWidget() is pair)
    h.table.setCurrentCell(0, 1)
    h.table.setFocus()
    qtbot.waitUntil(lambda: h.host is not None)
    h.table.editItem(h.table.item(0, 1))
    field = h.table.findChild(QLineEdit)
    qtbot.waitUntil(field.hasFocus)
    field.selectAll()
    qtbot.keyClicks(field, "Navy")
    qtbot.keyClick(field, Qt.Key.Key_Tab)
    qtbot.waitUntil(h.panel.correct.hasFocus, timeout=1400)
    assert h.pending == ["owner"]
    assert pair.value_edit.toPlainText() == "Navy"
    qtbot.keyClick(h.panel.correct, Qt.Key.Key_Space)
    assert not h.pending
    pair.value_edit.setFocus()
    qtbot.waitUntil(lambda: h.panel.parentWidget() is pair)
    assert h.panel.edit.isVisible()


@pytest.mark.parametrize("surface", ["details", "sheet"])
def test_history_wrapped_actions_fit_at_narrow_width(editor, qtbot, surface):
    from PySide6.QtCore import QPoint

    _, state, h = _historical_fields(editor, qtbot)
    state["attribute_sources"]["owner"]["event_name"] = (
        "The long-awaited change of authority in the northern provinces"
    )
    editor.resize(320, 800)
    editor.inspector.activate_section_id(surface)
    if surface == "sheet":
        qtbot.waitUntil(h.sheet.isVisible)
        h.sheet._pairs["owner"].value_edit.setPlainText("Navy")
    else:
        h.table.setCurrentCell(0, 1)
        h.table.item(0, 1).setText("Navy")
    panel = h.panel
    qtbot.waitUntil(panel.change.isVisible)

    def fits():
        bottom = panel.change.mapTo(panel, QPoint(0, panel.change.height())).y()
        return bottom <= panel.height() and (
            not h.host or panel.height() <= h.table.rowHeight(h._host_row())
        )

    qtbot.waitUntil(fits, timeout=1500)
    assert h.pending == ["owner"]

"""Phase 4 native tables, keyboard navigation and persisted source."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextTable
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QTextEdit

from src.commands.entity_commands import UpdateEntityCommand
from src.core.entities import Entity
from src.core.theme_manager import ThemeManager
from src.gui.widgets.prose_adapter import ProseAdapter
from src.gui.widgets.prose_table_menu import install_table_menus
from src.gui.widgets.wiki_link_presentation import LinkPresentation

pytestmark = pytest.mark.ci_fast
TABLE = "| Name | Title |\n| --- | :---: |\n| [[id:a\\|A]] | **B** |\n| 🌒 | ~~C~~ |"


@pytest.fixture
def editor(qtbot, init_theme_manager):
    def create(source):
        view = QTextEdit()
        qtbot.addWidget(view)
        view.resize(268, 220)
        adapter = ProseAdapter(
            view, source, lambda target: LinkPresentation("link_entity", target, True)
        )
        view.show()
        assert view.toPlainText() == adapter.session.view.text
        return adapter

    return create


def tables(view):
    return [
        t
        for t in view.document().rootFrame().childFrames()
        if isinstance(t, QTextTable)
    ]


def at(adapter, row, col, table=0):
    cursor = tables(adapter.view)[table].cellAt(row, col).firstCursorPosition()
    adapter.view.setTextCursor(cursor)


def coords(adapter):
    cursor = adapter.view.textCursor()
    cell = cursor.currentTable().cellAt(cursor)
    return cell.row(), cell.column()


def test_keyboard_traversal_and_both_frame_exits(editor):
    adapter = editor(TABLE)
    view = adapter.view
    view.setFocus()
    at(adapter, 1, 0)
    for key, expected in [
        (Qt.Key.Key_Tab, (1, 1)),
        (Qt.Key.Key_Backtab, (1, 0)),
        (Qt.Key.Key_Return, (2, 0)),
    ]:
        QTest.keyClick(view, key)
        assert coords(adapter) == expected
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert view.textCursor().currentTable() is None
    at(adapter, 0, 0)
    QTest.keyClick(view, Qt.Key.Key_Backtab)
    assert view.textCursor().currentTable() is None
    at(adapter, 2, 1)
    QTest.keyClick(view, Qt.Key.Key_Tab)
    assert view.textCursor().currentTable() is None
    assert not adapter.session.document.can_undo
    QTest.keyClicks(view, "After")
    assert adapter.session.document.current.source == TABLE + "\n\nAfter"


def test_paste_and_insert_table_in_surrounding_prose(editor):
    adapter = editor("BeforeAfter")
    view = adapter.view
    cursor = view.textCursor()
    cursor.setPosition(6)
    view.setTextCursor(cursor)
    adapter.paste(TABLE)
    assert adapter.session.document.current.source == "Before\n\n" + TABLE + "\n\nAfter"
    assert coords(adapter) == (0, 0)
    assert tables(view)[0].format().headerRowCount() == 1
    assert (
        view.document()
        .find("B", tables(view)[0].cellAt(1, 1).firstCursorPosition())
        .charFormat()
        .fontWeight()
        >= 700
    )
    assert (
        tables(view)[0].cellAt(2, 1).lastCursorPosition().charFormat().fontStrikeOut()
    )
    QTest.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert view.toPlainText() == "BeforeAfter" and view.textCursor().position() == 6
    adapter.command(adapter.session.tables.insert)
    assert coords(adapter) == (0, 0) and tables(view)[0].rows() == 3
    QTest.keyClicks(view, "First")
    assert view.textCursor().currentTable() is not None
    assert "| First |" in adapter.session.document.current.source


def test_mixed_list_quote_and_multiple_tables_keep_cell_identity(editor):
    source = "- List\n  - Child\n\n" + TABLE + "\n\n" + TABLE + "\n\n> Quote"
    adapter = editor(source)
    view = adapter.view
    assert len(tables(view)) == 2
    assert view.document().find("Child").currentList().format().indent() == 2
    assert view.document().find("Quote").blockFormat().indent() == 1
    at(adapter, 2, 0, 1)
    cursor = view.textCursor()
    cursor.movePosition(
        QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor
    )
    view.setTextCursor(cursor)
    assert cursor.selectedText() == "🌒"
    adapter.command(lambda: adapter.session.switch(False))
    assert view.textCursor().selectedText() == "🌒"
    adapter.command(lambda: adapter.session.switch(True))
    assert view.textCursor().currentTable() == tables(view)[1]
    QTest.keyClicks(view, "Night")
    assert (
        adapter.session.document.current.source
        == source[: source.rindex("🌒")] + "Night" + source[source.rindex("🌒") + 1 :]
    )
    assert view.toPlainText() == adapter.session.view.text


def test_theme_readonly_and_alignment(editor, qapp):
    adapter = editor(TABLE)
    view = adapter.view
    at(adapter, 1, 1)
    view.setReadOnly(True)
    adapter.command(adapter.session.tables.delete)
    adapter.insert("x")
    assert not adapter.session.document.can_undo
    view.setReadOnly(False)
    adapter.command(lambda: adapter.session.tables.align("right"))
    manager = ThemeManager()
    original = manager.current_theme_name
    try:
        for theme in ("light_mode", "dark_mode"):
            manager.set_theme(theme, persist=False)
            qapp.processEvents()
            assert coords(adapter) == (1, 1)
            table = tables(view)[0]
            assert (
                table.format().borderBrush().color().name()
                == manager.get_theme()["action_secondary_normal_border"].lower()
            )
            for r in range(table.rows()):
                assert (
                    table.cellAt(r, 1).firstCursorPosition().blockFormat().alignment()
                    == Qt.AlignmentFlag.AlignRight
                )
    finally:
        manager.set_theme(original, persist=False)
    QTest.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert adapter.session.document.current.source == TABLE


def test_empty_cell_paste_shape_and_history(editor):
    adapter = editor("")
    adapter.command(adapter.session.tables.insert)
    at(adapter, 2, 1)
    adapter.paste("alpha\nbeta | **literal**")
    assert "alpha beta | **literal**" in adapter.view.toPlainText()
    assert coords(adapter) == (2, 1)
    adapter.command(adapter.session.tables.column)
    assert coords(adapter) == (2, 2)
    adapter.command(adapter.session.tables.row)
    assert coords(adapter) == (3, 2)
    adapter.command(adapter.session.tables.delete)
    assert not tables(adapter.view)
    adapter.command(adapter.session.travel)
    assert coords(adapter) == (3, 2)


def test_structural_edit_save_reopen_and_persistent_undo(editor, db_service):
    source = "Before\n\n\n" + TABLE + "\n\nAfter"
    adapter = editor(source)
    at(adapter, 1, 1)
    adapter.command(adapter.session.tables.row)
    adapter.insert("Saved")
    updated = adapter.session.document.current.source
    entity = Entity(name="Synthetic", type="Place", description=source)
    db_service.insert_entity(entity)
    command = UpdateEntityCommand(entity.id, {"description": updated})
    assert command.execute(db_service).success
    reopened = editor(db_service.get_entity(entity.id).description)
    assert reopened.session.document.current.source == updated
    assert (
        tables(reopened.view)[0].rows() == 4 and "Saved" in reopened.view.toPlainText()
    )
    assert reopened.session.document.current.parsed.occurrences[0].target == "id:a"
    command.undo(db_service)
    assert db_service.get_entity(entity.id).description == source


def test_menu_routes_permission_and_workspace_focus_ownership(editor):
    adapter = editor("Before\n\n" + TABLE)
    view = adapter.view
    insert = QMenu("Insert", view)
    formatting = QMenu("Format", view)
    menu = install_table_menus(adapter, insert, formatting)
    assert insert.actions()[0].menu() == menu
    actions = {a.text(): a for a in menu.actions()}
    assert actions["Insert table"].isEnabled()
    assert not actions["Delete table"].isEnabled()
    assert not view.property("descriptionTableNavigation")
    at(adapter, 1, 1)
    menu.aboutToShow.emit()
    assert view.property("descriptionTableNavigation")
    assert not actions["Insert table"].isEnabled()
    actions["Insert row below"].trigger()
    assert tables(view)[0].rows() == 4 and coords(adapter) == (2, 1)
    QTest.keyClicks(view, "value")
    view.setTextCursor(view.document().find("value"))
    formatting.aboutToShow.emit()
    formatting.actions()[0].trigger()
    assert "~~value~~" in adapter.session.document.current.source
    view.setReadOnly(True)
    menu.aboutToShow.emit()
    assert not any(a.isEnabled() for a in actions.values())
    view.setReadOnly(False)
    adapter.command(lambda: adapter.session.switch(False))
    menu.aboutToShow.emit()
    assert not view.property("descriptionTableNavigation")
    assert not any(a.isEnabled() for a in actions.values())


def test_alignment_retains_reverse_selection_and_exact_undo(editor):
    adapter = editor(TABLE)
    view = adapter.view
    cursor = tables(view)[0].cellAt(2, 0).lastCursorPosition()
    cursor.movePosition(
        QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor
    )
    view.setTextCursor(cursor)
    adapter.command(lambda: adapter.session.tables.align("center"))
    assert view.textCursor().selectedText() == "🌒"
    assert view.textCursor().anchor() > view.textCursor().position()
    assert adapter.session.document.current.source == TABLE.replace(
        "| --- |", "| :---: |"
    )
    adapter.command(adapter.session.travel)
    assert view.textCursor().selectedText() == "🌒"
    assert adapter.session.document.current.source == TABLE

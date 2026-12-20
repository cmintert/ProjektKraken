"""Exercise the isolated Qt adapter through real keys and source commands."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTextEdit

from src.core.theme_manager import ThemeManager
from src.gui.widgets.prose_adapter import ProseAdapter
from src.gui.widgets.wiki_link_presentation import resolve_link_presentation

pytestmark = pytest.mark.ci_fast
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def adapter(qtbot, init_theme_manager):
    view = QTextEdit()
    qtbot.addWidget(view)
    view.resize(268, 220)
    adapter = ProseAdapter(
        view,
        "# 🌒\n\n\nA plain sentence\n\n[[id:x|Moon]]",
        lambda target: resolve_link_presentation(
            target, [("x", "Moon", "entity")], set()
        ),
    )
    view.show()
    return adapter


def test_local_typing_and_full_projection_agree(adapter):
    view = adapter.view
    cursor = view.document().find("plain")
    cursor.setPosition(cursor.selectionStart() + 2)
    view.setTextCursor(cursor)
    QTest.keyClicks(view, "xyz")
    assert view.toPlainText() == "🌒\n\nA plxyzain sentence\nMoon"
    assert (
        adapter.session.document.current.source
        == "# 🌒\n\n\nA plxyzain sentence\n\n[[id:x|Moon]]"
    )
    assert "parsed" not in vars(adapter.session.document.current)
    html = view.toHtml()
    pos = view.textCursor().position()
    adapter.command(lambda: adapter.session.switch(False))
    adapter.command(lambda: adapter.session.switch(True))
    assert view.toHtml() == html and view.textCursor().position() == pos
    assert view.document().find("Moon").charFormat().anchorHref() == "id:x"


def test_keyboard_format_modes_and_history(adapter):
    view = adapter.view
    cursor = view.document().find("plain")
    a, b = cursor.selectionStart(), cursor.selectionEnd()
    cursor.setPosition(b)
    cursor.setPosition(a, QTextCursor.MoveMode.KeepAnchor)
    view.setTextCursor(cursor)
    QTest.keyClick(view, Qt.Key.Key_B, CTRL)
    QTest.keyClick(view, Qt.Key.Key_I, CTRL)
    QTest.keyClick(view, Qt.Key.Key_2, CTRL)
    assert "## A ***plain*** sentence" in adapter.session.document.current.source
    assert view.textCursor().blockFormat().headingLevel() == 2
    assert view.document().find("plain").charFormat().fontItalic()
    adapter.command(lambda: adapter.session.switch(False))
    QTest.keyClick(view, Qt.Key.Key_Z, CTRL)
    assert "## A" not in view.toPlainText()
    adapter.command(lambda: adapter.session.switch(True))
    QTest.keyClick(view, Qt.Key.Key_Y, CTRL)
    assert view.textCursor().blockFormat().headingLevel() == 2
    assert view.textCursor().anchor() == b and view.textCursor().position() == a


def test_link_edit_undo_and_disabled_input(adapter):
    view = adapter.view
    view.setTextCursor(view.document().find("Moon"))
    QTest.keyClicks(view, "Sun")
    assert adapter.session.document.current.source.endswith("[[id:x|Sun]]")
    view.setEnabled(False)
    adapter.insert("x")
    assert adapter.session.document.current.source.endswith("[[id:x|Sun]]")


def test_unicode_delete_terminal_space_and_undo(adapter):
    view = adapter.view
    view.moveCursor(QTextCursor.MoveOperation.Start)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert "🌒" not in adapter.session.document.current.source
    QTest.keyClick(view, Qt.Key.Key_Z, CTRL)
    assert "🌒" in adapter.session.document.current.source
    view.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClicks(view, " ")
    assert adapter.session.view.rich and view.toPlainText().endswith("Moon ")


def test_transient_preedit_and_simple_commit(adapter, qapp):
    view = adapter.view
    view.moveCursor(QTextCursor.MoveOperation.Start)
    before = adapter.session.document.current
    qapp.sendEvent(view, QInputMethodEvent("に", []))
    assert adapter.session.document.current is before
    event = QInputMethodEvent()
    event.setCommitString("日")
    qapp.sendEvent(view, event)
    assert adapter.session.document.current.source.startswith("# 日🌒")
    assert view.toPlainText().startswith("日🌒")
    assert view.textCursor().position() == 1


def test_theme_selection_and_tab_ownership(adapter, qapp):
    view = adapter.view
    view.activateWindow()
    view.setFocus()
    qapp.processEvents()
    assert view.hasFocus() and view.tabChangesFocus()
    view.setTextCursor(view.document().find("Moon"))
    manager = ThemeManager()
    original = manager.current_theme_name
    try:
        for theme in ("light_mode", "dark_mode"):
            assert theme in manager.themes
            manager.set_theme(theme, persist=False)
            qapp.processEvents()
            assert (
                adapter.highlighter.theme["link_entity"]
                == manager.get_theme()["link_entity"]
            )
            assert view.textCursor().selectedText() == "Moon"
            assert view.textCursor().charFormat().toolTip() == "Entity: Moon"
            assert not adapter.session.document.can_undo
    finally:
        manager.set_theme(original, persist=False)

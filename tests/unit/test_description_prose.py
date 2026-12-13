"""Exercise the same writing surface installed in the two inspectors."""

import pytest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QTextCursor

from src.gui.widgets.wiki_text_edit import WikiTextEdit

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def writing(qtbot, init_theme_manager):
    wrapper = WikiTextEdit(source_first=True)
    qtbot.addWidget(wrapper)
    wrapper.resize(360, 320)
    wrapper.show()
    return wrapper


def test_source_fallback_and_readonly(writing, qtbot):
    view = writing.editor
    source = "intro\r\n\r\n~~~\r\n[[literal]]\r\n~~~"
    writing.load_description("one", source)
    assert view._view_mode == "source"
    assert writing.source_banner.isVisible()
    view.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClicks(view, "x")
    assert writing.get_wiki_text() == source + "x"
    view.undo()
    assert writing.get_wiki_text() == source
    writing.load_description("two", "- First\n- Second")
    assert view._view_mode == "rich"
    writing.setReadOnly(True)
    writing.toggle_view_mode()
    assert view._view_mode == "source"
    qtbot.keyClicks(view, "x")
    assert writing.get_wiki_text() == "- First\n- Second"
    assert not view._history.can_undo()


def test_toolbar_and_reverse_history(writing, qtbot):
    writing.load_description("one", "First\r\n\r\n\r\nNext")
    view = writing.editor
    cursor = view.textCursor()
    cursor.setPosition(5)
    cursor.setPosition(0, QTextCursor.MoveMode.KeepAnchor)
    view.setTextCursor(cursor)
    view.action_bold.trigger()
    assert writing.get_wiki_text() == "**First**\r\n\r\n\r\nNext"
    writing.toggle_view_mode()
    qtbot.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert writing.get_wiki_text() == "First\r\n\r\n\r\nNext"
    assert view.textCursor().selectedText() == "First"
    assert view.textCursor().anchor() > view.textCursor().position()


def test_native_replacement_and_link_picker(writing):
    writing.load_description("one", "A mistke\r\n\r\n> More")
    view = writing.editor
    view.document().find("mistke").insertText("mistake")
    assert writing.get_wiki_text() == "A mistake\r\n\r\n> More"
    view.insert_entry_link(view.document().find("More"), "More", "target")
    assert writing.get_wiki_text() == "A mistake\r\n\r\n> [[id:target|More]]"
    assert view._view_mode == "rich"
    view.undo()
    view.undo()
    assert writing.get_wiki_text() == "A mistke\r\n\r\n> More"


def test_paste_markdown_and_table_menu(writing, qtbot):
    view = writing.editor
    data = QMimeData()
    data.setData("text/markdown", b"- One\n- Two")
    view.insertFromMimeData(data)
    assert writing.get_wiki_text() == "- One\n- Two"
    assert view._view_mode == "rich"
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.keyClicks(view, "Three")
    assert writing.get_wiki_text() == "- One\n- Two\n- Three"
    writing.load_description("two", "")
    view._tables.actions["Insert table"].trigger()
    qtbot.keyClicks(view, "Key")
    view._tables.actions["Align column center"].trigger()
    assert ":---:" in writing.get_wiki_text()
    assert "Key" in writing.get_wiki_text()


def test_clear_paragraph_keeps_link_target_and_other_paragraphs(writing):
    source = "# **Name** and *[[id:q|Label]]*\n\n__Next__"
    writing.load_description("one", source)
    view = writing.editor
    view.action_body.trigger()
    assert writing.get_wiki_text() == "Name and [[id:q|Label]]\n\n__Next__"
    view.undo()
    assert writing.get_wiki_text() == source


def test_paste_keeps_ordinary_link_destination(writing):
    data = QMimeData()
    data.setText("Guide")
    data.setHtml('<a href="https://example.org/guide">Guide</a>')
    writing.editor.insertFromMimeData(data)
    assert writing.get_wiki_text() == "[Guide](https://example.org/guide)"
    writing.editor.undo()
    assert writing.get_wiki_text() == ""


def test_source_heading_offsets_and_grouped_typing(writing, qtbot):
    writing.load_description("one", "🌒\n\n# Notes")
    view = writing.editor
    writing.toggle_view_mode()
    assert view.get_headings()[0][2] == view.document().find("#").selectionStart()
    view.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClicks(view, " here")
    assert writing.get_wiki_text().endswith("Notes here")
    view.undo()
    assert writing.get_wiki_text() == "🌒\n\n# Notes"
    view.redo()
    assert writing.get_wiki_text().endswith("Notes here")


def test_start_emphasis_and_replace_whole_draft(writing, qtbot):
    view = writing.editor
    view.action_bold.trigger()
    qtbot.keyClicks(view, "Word next")
    assert writing.get_wiki_text() == "**Word** next"
    view.selectAll()
    qtbot.keyClick(view, Qt.Key.Key_Delete)
    assert writing.get_wiki_text() == ""
    view.undo()
    assert writing.get_wiki_text() == "**Word** next"

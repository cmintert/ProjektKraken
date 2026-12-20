"""Exercise production format menus in both description modes."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from src.gui.widgets.wiki_text_edit import WikiTextEdit

pytestmark = pytest.mark.ci_fast


@pytest.fixture(params=["rich", "source"])
def writing(request, qtbot, init_theme_manager):
    w = WikiTextEdit(source_first=True)
    qtbot.addWidget(w)
    w.resize(340, 400)
    w.show()
    w.load_description("one", "Word")
    if request.param == "source":
        w.toggle_view_mode()
    assert w.editor._view_mode == request.param
    return w


def reload_in_mode(w, source):
    mode = w.editor._view_mode
    w.load_description("two", source)
    if w.editor._view_mode != mode:
        w.toggle_view_mode()
    assert w.editor._view_mode == mode


def trigger(w, name, menu="Format"):
    m = w.toolbar_presentation._menus[menu]
    m.aboutToShow.emit()
    action = next(a for a in m.actions() if a.text() == name)
    assert action.isEnabled()
    action.trigger()


@pytest.mark.parametrize(
    "name,expected",
    [
        ("Bold", "**Word**"),
        ("Italic", "*Word*"),
        ("Strikethrough", "~~Word~~"),
        ("Highlight", "==Word=="),
        ("Bulleted list", "- Word"),
        ("Numbered list", "1. Word"),
        ("Blockquote", "> Word"),
        ("Inline code", "`Word`"),
        ("Heading 1", "# Word"),
        ("Heading 2", "## Word"),
        ("Heading 3", "### Word"),
    ],
)
def test_format(writing, name, expected):
    v = writing.editor
    mode = v._view_mode
    v.selectAll()
    trigger(writing, name, "Headings" if name.startswith("Heading") else "Format")
    assert v.get_wiki_text() == expected, writing.link_notice.text()
    assert v._view_mode == mode
    v.undo()
    assert v.get_wiki_text() == "Word"
    v.redo()
    assert v.get_wiki_text() == expected
    if not name.startswith("Heading"):
        trigger(writing, name)
        assert v.get_wiki_text() == "Word", writing.link_notice.text()


def test_clear(writing):
    v = writing.editor
    reload_in_mode(writing, "# **Word** and ~~old~~ ==new==")
    trigger(writing, "Clear Formatting")
    assert v.get_wiki_text() == "Word and old new", writing.link_notice.text()


def test_indent(writing):
    v = writing.editor
    trigger(writing, "Indent")
    expected = "    Word" if v._view_mode == "source" else "  Word"
    assert v.get_wiki_text() == expected, writing.link_notice.text()
    v.undo()
    assert v.get_wiki_text() == "Word"
    v.redo()
    assert v.get_wiki_text() == expected
    trigger(writing, "Outdent")
    assert v.get_wiki_text() == "Word"


def test_shortcut(writing, qtbot):
    v = writing.editor
    v.setFocus()
    v.selectAll()
    qtbot.keyClick(v, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    assert v.get_wiki_text() == "**Word**"


def test_read_only(writing):
    v = writing.editor
    v.selectAll()
    writing.setReadOnly(True)
    m = writing.toolbar_presentation._menus["Format"]
    m.aboutToShow.emit()
    for a in m.actions():
        if not a.isSeparator():
            assert not a.isEnabled(), a.text()
            a.trigger()
    assert v.get_wiki_text() == "Word"


def test_empty_heading(writing, qtbot):
    v = writing.editor
    reload_in_mode(writing, "")
    trigger(writing, "Heading 2", "Headings")
    qtbot.keyClicks(v, "Title")
    assert v.get_wiki_text() == "## Title", writing.link_notice.text()


def test_source_selection_with_fence(writing):
    v = writing.editor
    prefix = "~~~\nraw\n~~~\n\n"
    writing.load_description("fenced", prefix + "**Moon🌙**")
    c = v.textCursor()
    c.movePosition(QTextCursor.MoveOperation.End)
    c.movePosition(
        QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor
    )
    v.setTextCursor(c)
    trigger(writing, "Bold")
    assert v.get_wiki_text() == prefix + "Moon🌙", writing.link_notice.text()
    v.undo()
    assert v.get_wiki_text() == prefix + "**Moon🌙**"


def test_task(writing):
    v = writing.editor
    trigger(writing, "Task list item", "Insert")
    trigger(writing, "Toggle task")
    assert v.get_wiki_text() == "- [x] Word"


def test_table(writing):
    v = writing.editor
    mode = v._view_mode
    v.moveCursor(QTextCursor.MoveOperation.End)
    v._tables.actions["Insert table"].trigger()
    assert "---" in v.get_wiki_text(), writing.link_notice.text()
    for name in [
        "Align column center",
        "Insert row below",
        "Insert column right",
        "Delete column",
        "Delete row",
        "Delete table",
    ]:
        action = v._tables.actions[name]
        assert action.isEnabled(), name
        old = v.get_wiki_text()
        action.trigger()
        assert old != v.get_wiki_text(), (name, writing.link_notice.text())
        assert v._view_mode == mode
    assert v.get_wiki_text() == "Word"

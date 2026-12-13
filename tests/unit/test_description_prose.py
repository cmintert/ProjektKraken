"""Exercise the same writing surface installed in the two inspectors."""

import pytest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QColor, QImage, QTextCharFormat, QTextCursor

from src.gui.widgets.wiki_text_edit import WikiTextEdit

pytestmark = pytest.mark.ci_fast

CITY_TABLE = "| City | Population |\n| :--- | ---: |\n| Highcastle | 12000 |"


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


@pytest.mark.parametrize("exit_key", [Qt.Key.Key_Return, Qt.Key.Key_Backspace])
def test_leave_quote_before_table_with_keyboard(writing, qtbot, exit_key):
    quote = "- Northwatch\n\n> The crown remembers every oath.\n> dfsf\n> fdf"
    source = quote + "\n\n" + CITY_TABLE
    writing.load_description("one", source)
    view = writing.editor
    view.setFocus()
    cursor = view.document().find("fdf")
    cursor.clearSelection()
    view.setTextCursor(cursor)
    qtbot.keyClick(view, Qt.Key.Key_Return)
    assert view.textCursor().blockFormat().indent() == 1
    qtbot.keyClick(view, exit_key)
    assert writing.link_notice.isHidden(), writing.link_notice.text()
    assert view.textCursor().blockFormat().indent() == 0
    assert not view.textCursor().currentTable()
    assert view.textCursor().block().text() == ""
    view.undo()
    assert view.textCursor().blockFormat().indent() == 1
    view.redo()
    qtbot.keyClicks(view, "Outside the quote.")
    assert writing.get_wiki_text() == quote + "\n\nOutside the quote.\n\n" + CITY_TABLE
    assert view._view_mode == "rich"
    qtbot.keyClick(view, Qt.Key.Key_Home)
    qtbot.keyClick(view, Qt.Key.Key_Down)
    assert view.textCursor().currentTable()
    qtbot.keyClick(view, Qt.Key.Key_Up)
    assert view.textCursor().block().text() == "Outside the quote."
    assert view.textCursor().blockFormat().indent() == 0


@pytest.mark.parametrize("marker", ["> ", "- ", "3. "])
@pytest.mark.parametrize(
    "tail", ["\n\n" + CITY_TABLE, "\n\nAfter", "\n\n# Title", "\n> More", "\n", ""]
)
def test_exit_one_level_and_type_before_neighbor(writing, qtbot, marker, tail):
    source = (marker + "First" + tail).replace("\n", "\r\n")
    writing.load_description("one", source)
    view = writing.editor
    view.setFocus()
    cursor = view.document().find("First")
    cursor.clearSelection()
    view.setTextCursor(cursor)
    for _ in range(2):
        qtbot.keyClick(view, Qt.Key.Key_Return)
    assert writing.link_notice.isHidden(), writing.link_notice.text()
    assert not view.textCursor().currentList()
    assert view.textCursor().blockFormat().indent() == 0
    writing.toggle_view_mode()
    writing.toggle_view_mode()
    qtbot.keyClicks(view, "Body")
    assert view._view_mode == "rich"
    assert view.textCursor().block().text() == "Body"
    newline = "\r\n" if tail else "\n"
    assert writing.get_wiki_text().startswith(marker + "First" + newline * 2 + "Body")
    assert writing.get_wiki_text().endswith(tail.replace("\n", "\r\n"))
    for _ in range(3):
        view.undo()
    assert writing.get_wiki_text() == source


@pytest.mark.parametrize(
    "source, expected",
    [
        ("> > First", "> First"),
        ("> Earlier\n> **First**", "> Earlier\n\n**First**"),
        ("> First\n\n" + CITY_TABLE, "First\n\n" + CITY_TABLE),
    ],
)
def test_backspace_at_quote_start_keeps_words(writing, qtbot, source, expected):
    writing.load_description("one", source)
    view = writing.editor
    cursor = view.document().find("First")
    cursor.setPosition(cursor.selectionStart())
    view.setTextCursor(cursor)
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    assert writing.get_wiki_text() == expected
    assert view.textCursor().atBlockStart()
    view.undo()
    assert writing.get_wiki_text() == source


@pytest.mark.parametrize("tail", ["\n> Next", "\n\nAfter", "\n\n" + CITY_TABLE])
def test_continue_quote_with_spaces_and_leave_it(writing, qtbot, tail):
    writing.load_description("one", "> **First**" + tail)
    view = writing.editor
    cursor = view.document().find("First")
    cursor.clearSelection()
    view.setTextCursor(cursor)
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.keyClicks(view, "Another quoted line.")
    assert view._view_mode == "rich"
    assert view.textCursor().blockFormat().indent() == 1
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.keyClicks(view, "Normal text.")
    assert view._view_mode == "rich"
    assert view.textCursor().blockFormat().indent() == 0
    assert writing.get_wiki_text() == (
        "> **First**\n> Another quoted line.\n\nNormal text.\n\n" + tail.lstrip("\n")
    )


def test_empty_first_quote_before_table(writing, qtbot):
    writing.load_description("one", "> \n\n" + CITY_TABLE)
    view = writing.editor
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.keyClicks(view, "Plain text")
    assert view._view_mode == "rich"
    assert writing.get_wiki_text() == "Plain text\n\n" + CITY_TABLE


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


@pytest.mark.parametrize("source_mode", [False, True])
@pytest.mark.parametrize(
    "token,visible", [("[[id:123|Moon]]", "Moon"), ("**Bold**", "Bold")]
)
def test_exact_clipboard(writing, source_mode, token, visible):
    writing.load_description("one", f"See {token} here")
    view = writing.editor
    if source_mode:
        writing.toggle_view_mode()
    shown = token if source_mode else visible
    view.setTextCursor(view.document().find(shown))
    data = view.createMimeDataFromSelection()
    assert data.text() == shown
    assert bytes(data.data("text/markdown")).decode() == token
    writing.load_description("two", "")
    view.insertFromMimeData(data)
    assert writing.get_wiki_text() == token
    view.undo()
    assert writing.get_wiki_text() == ""
    view.redo()
    assert writing.get_wiki_text() == token


def test_clipboard_preserves_document_and_table_link(writing):
    source = "# Port\r\n\r\n| H | C |\r\n| --- | --- |\r\n| [[id:123\\|Moon]] | Home |"
    writing.load_description("one", source)
    view = writing.editor
    view.selectAll()
    data = view.createMimeDataFromSelection()
    assert bytes(data.data("text/markdown")).decode() == source
    writing.load_description("two", "Replace **everything**")
    view.selectAll()
    view.insertFromMimeData(data)
    assert writing.get_wiki_text() == source
    assert view._view_mode == "rich"
    view.setTextCursor(view.document().find("Moon"))
    link = view.createMimeDataFromSelection()
    assert bytes(link.data("text/markdown")).decode() == "[[id:123|Moon]]"
    view.setTextCursor(view.document().find("Home"))
    view.insertFromMimeData(link)
    assert writing.get_wiki_text() == source.replace("Home", "[[id:123\\|Moon]]")
    assert view._view_mode == "rich"
    view.undo()
    assert writing.get_wiki_text() == source
    view.undo()
    assert writing.get_wiki_text() == "Replace **everything**"


@pytest.mark.parametrize("snippet", ["See Mo", "oon here", "Mo"])
def test_partial_clipboard_excludes_hidden_syntax(writing, snippet):
    writing.load_description("one", "See **[[id:123|Moon]]** here")
    view = writing.editor
    view.setTextCursor(view.document().find(snippet))
    data = view.createMimeDataFromSelection()
    assert bytes(data.data("text/markdown")).decode() == snippet


@pytest.mark.parametrize("body", ["{} two", "one {}"])
def test_link_inside_longer_emphasis(writing, body):
    token = "[[id:123|Moon]]"
    writing.load_description("one", "**" + body.format(token) + "**")
    view = writing.editor
    view.setTextCursor(view.document().find("Moon"))
    assert (
        bytes(view.createMimeDataFromSelection().data("text/markdown")).decode()
        == token
    )


def test_native_repeated_label(writing):
    original = "\U0001f312 [[id:123|Moon]]Moon"
    writing.load_description("one", original)
    view = writing.editor
    view.document().find("Moon").removeSelectedText()
    assert writing.get_wiki_text() == "\U0001f312 Moon"
    view.undo()
    assert writing.get_wiki_text() == original


@pytest.mark.parametrize("context", [False, True])
def test_cut_repeated_label(writing, qtbot, context, request):
    from PySide6.QtWidgets import QApplication

    if QApplication.platformName() != "offscreen":
        pytest.skip("Only write to an isolated clipboard")
    request.addfinalizer(QApplication.clipboard().clear)
    original = "[[id:123|Moon]] Moon"
    writing.load_description("one", original)
    view = writing.editor
    view.setTextCursor(view.document().find("Moon "))
    changes = []
    view.textChanged.connect(lambda: changes.append(writing.get_wiki_text()))
    if context:
        menu = view.createStandardContextMenu()
        next(a for a in menu.actions() if a.objectName() == "edit-cut").trigger()
    else:
        qtbot.keyClick(view, Qt.Key.Key_X, Qt.KeyboardModifier.ControlModifier)
    assert changes == ["Moon"]
    qtbot.keyClick(view, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert writing.get_wiki_text() == original
    view.undo()
    assert writing.get_wiki_text() == "Moon"
    view.undo()
    assert writing.get_wiki_text() == original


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


def test_list_and_cell_metrics_keep_native_structure(writing):
    source = "Body\n\n- One\n- Two\n\n| Key | Value |\n| --- | ---: |\n| A | 123 |"
    writing.load_description("one", source)
    view = writing.editor
    doc = view.document()
    item = doc.find("One")
    assert item.currentList().count() == 2
    assert (
        item.blockFormat().bottomMargin()
        < doc.find("Body").blockFormat().bottomMargin()
    )
    assert item.blockCharFormat().fontFamilies()
    cell = doc.find("123")
    table = cell.currentTable()
    assert table.format().borderCollapse()
    assert table.format().cellPadding() == 8
    assert (
        table.cellAt(cell).format().verticalAlignment()
        == QTextCharFormat.VerticalAlignment.AlignMiddle
    )
    assert cell.blockFormat().bottomMargin() == 0
    assert cell.blockFormat().alignment() == Qt.AlignmentFlag.AlignRight
    assert writing.get_wiki_text() == source
    assert not view._history.can_undo()


@pytest.mark.parametrize("theme", ["light_mode", "dark_mode"])
def test_quote_rules_follow_nesting_and_scroll(qtbot, isolated_theme_manager, theme):
    isolated_theme_manager.set_theme(theme, persist=False)
    writing = WikiTextEdit(source_first=True)
    qtbot.addWidget(writing)
    view = writing.editor
    view.setFixedSize(352, 240)
    source = "Before\n\n" * 12 + "> Outer\n> > Nested\n\nAfter"
    writing.load_description("one", source)
    writing.show()
    view.setTextCursor(view.document().find("Nested"))
    view.ensureCursorVisible()
    writing.setReadOnly(True)
    image = QImage(view.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    view.render(image)
    doc = view.document()
    assert view.verticalScrollBar().value() > 0
    color = QColor(isolated_theme_manager.get_theme()["text_dim"])
    for label, depth in (("Outer", 1), ("Nested", 2)):
        y = view.cursorRect(doc.find(label)).center().y()
        for level in range(depth):
            x = round(doc.documentMargin() + (level + 0.5) * doc.indentWidth())
            assert image.pixelColor(x, y) == color
    assert writing.get_wiki_text() == source
    assert view.textCursor().selectedText() == "Nested"
    assert not view._history.can_undo()

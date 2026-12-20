"""Exercise the same writing surface installed in the two inspectors."""

import pytest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QInputMethodEvent,
    QTextCharFormat,
    QTextCursor,
)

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


@pytest.mark.parametrize("marker", ["# North", "**Queen", "- Port", "| :---", "8500 |"])
def test_banner_returns_from_hidden_syntax(writing, qtbot, marker):
    source = (
        "# North\r\n\r\n**Queen**\r\n\r\n- Port\r\n\r\n"
        + CITY_TABLE
        + "\n| Silverport | 8500 |"
    )
    writing.set_adaptive_width(True)
    writing.setFixedWidth(300)
    writing.load_description("one", source)
    view = writing.editor
    writing.action_toggle_mode.trigger()
    cursor = view.document().find(marker)
    assert not cursor.isNull()
    cursor.setPosition(
        cursor.selectionStart() if marker != "8500 |" else cursor.selectionEnd()
    )
    view.setTextCursor(cursor)
    changes = []
    view.textChanged.connect(lambda: changes.append(True))
    button = writing.rendered_button
    qtbot.waitUntil(button.isVisible)
    assert button.text() == "Rendered view"
    assert button.defaultAction() is writing.action_toggle_mode
    assert writing.source_banner.rect().contains(button.geometry())
    assert button.width() >= button.sizeHint().width()
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert view._view_mode == "rich"
    assert view.document().find("Silverport").currentTable()
    assert writing.source_banner.isHidden()
    assert writing.link_notice.isHidden()
    assert writing.get_wiki_text() == source
    assert not changes and not view._history.can_undo()
    if marker == "- Port":
        assert view.textCursor().block().text() == "Port"
    qtbot.waitUntil(view.hasFocus)


def test_keyboard_return_keeps_selection_and_history(writing, qtbot):
    writing.load_description("one", "# North")
    view = writing.editor
    view.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClicks(view, "ern")
    writing.toggle_view_mode()
    cursor = view.textCursor()
    cursor.setPosition(0, QTextCursor.MoveMode.KeepAnchor)
    view.setTextCursor(cursor)
    writing.rendered_button.setFocus()
    qtbot.keyClick(writing.rendered_button, Qt.Key.Key_Space)
    assert view._view_mode == "rich"
    assert view.textCursor().selectedText() == "Northern"
    assert view.textCursor().position() == 0
    view.undo()
    assert writing.get_wiki_text() == "# North"
    writing.toggle_view_mode()
    writing.setReadOnly(True)
    view.moveCursor(QTextCursor.MoveOperation.Start)
    writing.action_toggle_mode.trigger()
    assert view._view_mode == "rich" and view.isReadOnly()


def test_banner_explains_unsupported_source_and_retries(writing, qtbot):
    source = "~~~\ncode\n~~~"
    writing.load_description("one", source)
    view = writing.editor
    qtbot.mouseClick(writing.rendered_button, Qt.MouseButton.LeftButton)
    assert writing.get_wiki_text() == source
    assert writing.link_notice.isVisible()
    assert "requires Markdown source" in writing.link_notice.text()
    assert not view._history.can_undo()
    view.selectAll()
    view.prose.insert("# North")
    view.moveCursor(QTextCursor.MoveOperation.Start)
    qtbot.mouseClick(writing.rendered_button, Qt.MouseButton.LeftButton)
    assert view._view_mode == "rich"
    view.undo()
    assert writing.get_wiki_text() == source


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


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_northern_kingdom_spacing(writing, qtbot, nl):
    view = writing.editor
    writing.resize(760, 860)
    intro = (
        "# The Northern Kingdom\n\nThe kingdom was founded by **Queen Eleanor**."
        "\n\n## Major cities\n\n- Highcastle\n- Silverport\n- Northwatch"
        "\n\n> The crown remembers every oath."
    )
    gaps = []
    for count in range(6):
        source = (intro + "\n" * (count + 1) + CITY_TABLE).replace("\n", nl)
        writing.load_description(str(count), source)
        doc = view.document()
        quote = doc.find("oath").block()
        city = doc.find("City").block()
        assert city.blockNumber() - quote.blockNumber() == max(1, count)
        gap = (
            view.cursorRect(QTextCursor(city)).top()
            - view.cursorRect(QTextCursor(quote)).top()
        )
        gaps.append(gap)
        writing.toggle_view_mode()
        assert doc.blockCount() == len(source.split(nl))
        positions = [
            view.cursorRect(QTextCursor(doc.findBlockByNumber(i))).top()
            for i in range(doc.blockCount())
        ]
        steps = [b - a for a, b in zip(positions, positions[1:])]
        assert max(steps) - min(steps) <= 1
        assert doc.begin().blockFormat().bottomMargin() == 0
        writing.toggle_view_mode()
        assert writing.get_wiki_text() == source
    height = view.cursorRect(view.document().find("oath")).height()
    assert all(b - a >= height for a, b in zip(gaps[1:], gaps[2:])), gaps


@pytest.mark.parametrize("key", [Qt.Key.Key_Backspace, Qt.Key.Key_Delete])
def test_edit_gap_before_table(writing, qtbot, key):
    view = writing.editor
    source = "First\n\n\n" + CITY_TABLE
    writing.load_description("one", source)
    view.setTextCursor(QTextCursor(view.document().findBlockByNumber(1)))
    qtbot.keyClick(view, Qt.Key.Key_Return)
    assert writing.get_wiki_text() == "First\n\n\n\n" + CITY_TABLE
    assert view.textCursor().blockNumber() == 2
    qtbot.keyClick(view, key)
    assert writing.get_wiki_text() == source
    view.undo()
    assert writing.get_wiki_text() == "First\n\n\n\n" + CITY_TABLE
    view.redo()
    view.setTextCursor(QTextCursor(view.document().findBlockByNumber(1)))
    qtbot.keyClicks(view, "Body")
    assert writing.get_wiki_text() == "First\n\nBody\n\n" + CITY_TABLE


def test_outer_blank_lines_keep_keyboard_boundaries(writing, qtbot):
    source = "\nTitle\n\n"
    writing.load_description("one", source)
    view = writing.editor
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    assert writing.get_wiki_text() == source
    view.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClick(view, Qt.Key.Key_Delete)
    assert writing.get_wiki_text() == source
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    assert writing.get_wiki_text() == "\nTitle"
    view.undo()
    assert writing.get_wiki_text() == source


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


@pytest.mark.parametrize("key", [Qt.Key.Key_Backspace, Qt.Key.Key_Delete])
@pytest.mark.parametrize("source_mode", [False, True])
def test_word_deletion(writing, qtbot, key, source_mode):
    source = "First second third"
    writing.load_description("one", source)
    if source_mode:
        writing.toggle_view_mode()
    view = writing.editor
    cursor = view.textCursor()
    cursor.setPosition(6 if key == Qt.Key.Key_Delete else 13)
    view.setTextCursor(cursor)
    qtbot.keyClick(view, key, Qt.KeyboardModifier.ControlModifier)
    assert writing.get_wiki_text() == "First third"
    view.undo()
    assert writing.get_wiki_text() == source
    assert not view.textCursor().hasSelection()
    assert view.textCursor().position() == (6 if key == Qt.Key.Key_Delete else 13)


@pytest.mark.parametrize("left,right", [("**One**", "Two"), ("One", "[[id:2|Two]]")])
def test_join_next_to_inline_formatting(writing, qtbot, left, right):
    source = left + "\r\n\r\n" + right
    writing.load_description("one", source)
    view = writing.editor
    view.moveCursor(QTextCursor.MoveOperation.End)
    view.moveCursor(QTextCursor.MoveOperation.StartOfBlock)
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    assert writing.get_wiki_text() == left + right
    assert view._view_mode == "rich"
    assert view.textCursor().position() == 3
    view.undo()
    assert writing.get_wiki_text() == source
    assert not view.textCursor().hasSelection()
    assert view.textCursor().atBlockStart()


@pytest.mark.parametrize("prefix,expected", [("- ", "\r\n"), ("  - ", "- ")])
def test_backspace_promotes_populated_item(writing, qtbot, prefix, expected):
    source = "- One\r\n" + prefix + "**Two**"
    writing.load_description("one", source)
    view = writing.editor
    view.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClick(view, Qt.Key.Key_Home)
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    assert writing.get_wiki_text() == "- One\r\n" + expected + "**Two**"
    assert view.textCursor().atBlockStart()
    view.undo()
    assert writing.get_wiki_text() == source


def test_replace_formatted_selection_with_keyboard(writing, qtbot):
    source = "First **second** and [[id:3|third]]"
    writing.load_description("one", source)
    view = writing.editor
    view.setTextCursor(view.document().find("second and"))
    qtbot.keyClicks(view, "X")
    assert writing.get_wiki_text() == "First X [[id:3|third]]"
    view.undo()
    assert writing.get_wiki_text() == source
    assert view.textCursor().selectedText() == "second and"


def test_cancel_and_commit_preedit_over_selection(writing, qapp):
    source = "See [[id:123|Moon]]"
    writing.load_description("one", source)
    view = writing.editor
    view.setTextCursor(view.document().find("Moon"))
    changes = []
    view.textChanged.connect(lambda: changes.append(writing.get_wiki_text()))
    for preedit in ["つ", "つき", ""]:
        qapp.sendEvent(view, QInputMethodEvent(preedit, []))
        assert view.textCursor().block().layout().preeditAreaText() == preedit
        assert writing.get_wiki_text() == source
        assert view.textCursor().selectedText() == "Moon"
        assert not changes and not view._history.can_undo()
    qapp.sendEvent(view, QInputMethodEvent("つき", []))
    commit = QInputMethodEvent()
    commit.setCommitString("月")
    qapp.sendEvent(view, commit)
    assert changes == ["See [[id:123|月]]"]
    view.undo()
    assert writing.get_wiki_text() == source
    assert view.textCursor().selectedText() == "Moon"


@pytest.mark.parametrize("source_mode", [False, True])
def test_ime_replacement_and_continued_composition(writing, qapp, source_mode):
    source = "Before\r\n\r\nMoon 🌒"
    writing.load_description("one", source)
    if source_mode:
        writing.toggle_view_mode()
    view = writing.editor
    view.moveCursor(QTextCursor.MoveOperation.End)
    changes = []
    view.textChanged.connect(lambda: changes.append(writing.get_wiki_text()))
    event = QInputMethodEvent("あ", [])
    event.setCommitString("月", -2, 2)
    qapp.sendEvent(view, event)
    assert changes == [source[:-1] + "月"]
    assert view.textCursor().block().layout().preeditAreaText() == "あ"
    event = QInputMethodEvent()
    event.setCommitString("", -1, 1)
    qapp.sendEvent(view, event)
    assert changes[-1] == source[:-1]
    assert len(changes) == 2
    view.undo()
    view.undo()
    assert writing.get_wiki_text() == source
    assert view.textCursor().atEnd() and not view.textCursor().hasSelection()


@pytest.mark.parametrize("offset,length", [(-1, 1), (-3, 1), (0, 1)])
def test_invalid_ime_range_preserves_draft(writing, qapp, offset, length):
    writing.load_description("one", "🌒")
    view = writing.editor
    view.moveCursor(QTextCursor.MoveOperation.End)
    event = QInputMethodEvent()
    event.setCommitString("x", offset, length)
    qapp.sendEvent(view, event)
    assert writing.get_wiki_text() == "🌒"
    assert not view._history.can_undo()
    assert view.textCursor().atEnd()
    assert writing.link_notice.isVisible()


def test_word_delete_keeps_cell_boundary(writing, qtbot):
    writing.load_description("one", CITY_TABLE)
    view = writing.editor
    cursor = view.document().find("Highcastle")
    cursor.clearSelection()
    view.setTextCursor(cursor)
    qtbot.keyClick(view, Qt.Key.Key_Delete, Qt.KeyboardModifier.ControlModifier)
    assert writing.get_wiki_text() == CITY_TABLE
    assert not view._history.can_undo()
    qtbot.keyClick(view, Qt.Key.Key_Backspace, Qt.KeyboardModifier.ControlModifier)
    assert writing.get_wiki_text() == CITY_TABLE.replace("Highcastle", "")
    view.undo()
    assert writing.get_wiki_text() == CITY_TABLE
    assert view.textCursor().atBlockEnd()


def test_ime_selection_and_adjacent_replacement(writing, qapp):
    writing.load_description("one", "one two three")
    view = writing.editor
    view.setTextCursor(view.document().find("two"))
    event = QInputMethodEvent()
    event.setCommitString("!", -1, 1)
    qapp.sendEvent(view, event)
    assert writing.get_wiki_text() == "one! three"
    view.undo()
    assert view.textCursor().selectedText() == "two"
    event = QInputMethodEvent()
    event.setCommitString("X", 1, 1)
    qapp.sendEvent(view, event)
    assert writing.get_wiki_text() == "one two three"
    assert view.textCursor().selectedText() == "two"
    assert view._history.can_redo()


@pytest.mark.parametrize("source_mode", [False, True])
def test_typing_preserves_unaffected_blocks(writing, qtbot, monkeypatch, source_mode):
    from src.core.markdown_prose import ProseProjection

    original = "Intro.\r\n\r\n# Moon 🌒\r\n\r\n[[id:123|Port]]\r\n\r\n" + CITY_TABLE
    writing.load_description("one", original)
    view = writing.editor
    if source_mode:
        writing.toggle_view_mode()
    view.moveCursor(QTextCursor.MoveOperation.Start)
    view.moveCursor(QTextCursor.MoveOperation.EndOfBlock)
    session = view.prose.session
    renders = []
    render = view.prose._render

    def track_render():
        renders.append(True)
        render()

    monkeypatch.setattr(view.prose, "_render", track_render)
    changes = []
    view.textChanged.connect(lambda: changes.append(writing.get_wiki_text()))
    keys = " A new line, here."
    for key in keys:
        qtbot.keyClicks(view, key)
        assert not renders
        assert "parsed" not in vars(session.document.current)
        assert session.view == ProseProjection.build(
            session.document.current, rich=not source_mode
        )
        assert view.toPlainText() == session.view.text
    assert len(changes) == len(keys)
    assert changes[-1] == original.replace("Intro.", "Intro." + keys)
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    assert not renders
    assert writing.get_wiki_text() == original.replace("Intro.", "Intro." + keys[:-1])
    assert session.view == ProseProjection.build(
        session.document.current, rich=not source_mode
    )
    view.undo()
    view.undo()
    assert writing.get_wiki_text() == original
    view.redo()
    assert writing.get_wiki_text() == original.replace("Intro.", "Intro." + keys)


@pytest.mark.parametrize(
    "line",
    ["# North", "- North", "> North", "**Port** in North", "[[id:1|Port]] in North"],
)
def test_local_typing_retains_block_format_and_link_targets(writing, qtbot, line):
    from src.core.markdown_prose import ProseProjection

    writing.load_description("one", line + "\r\n\r\n[[id:2|South]]")
    view = writing.editor
    view.moveCursor(QTextCursor.MoveOperation.EndOfBlock)
    session = view.prose.session
    for key in " east.":
        qtbot.keyClicks(view, key)
        assert "parsed" not in vars(session.document.current)
        assert session.view == ProseProjection.build(session.document.current)
    html = view.toHtml()
    position = view.textCursor().position()
    writing.toggle_view_mode()
    writing.toggle_view_mode()
    assert view.toHtml() == html
    assert view.textCursor().position() == position
    assert view.document().find("South").charFormat().anchorHref() == "id:2"


def test_source_link_lookup_is_lazy_and_revision_scoped(writing, monkeypatch):
    from src.core import markdown_document

    source = "Notes\r\n\r\n🌒 [[id:123|Moon]]\r\n\r\n`[[Literal]]`"
    writing.load_description("one", source)
    view = writing.editor
    writing.toggle_view_mode()
    parses = []
    parse = markdown_document.parse_content

    def tracked(*args, **kwargs):
        parses.append(args[0])
        return parse(*args, **kwargs)

    monkeypatch.setattr(markdown_document, "parse_content", tracked)
    view.insertPlainText("New ")
    assert not parses
    view.setTextCursor(view.document().find("Moon"))
    assert view.link_target_at_cursor() == "id:123"
    assert writing.action_open_link.isEnabled()
    view.setTextCursor(view.document().find("Literal"))
    assert not view.link_target_at_cursor()
    assert not writing.action_open_link.isEnabled()
    assert parses == ["New " + source]
    view.setTextCursor(view.document().find("123"))
    view.prose.insert("456")
    assert view.link_target_at_cursor() == "id:456"
    assert len(parses) == 2
    view.moveCursor(QTextCursor.MoveOperation.End)
    view.insertPlainText(" appended")
    assert not writing.action_open_link.isEnabled()
    assert len(parses) == 2


def test_local_source_typing_ignores_fenced_links(writing, qtbot):
    source = "~~~\r\n[[Hidden]]\r\n~~~\r\n\r\n[[Visible]]"
    writing.load_description("one", source)
    view = writing.editor
    assert view._view_mode == "source"
    view.setTextCursor(view.document().find("Hidden"))
    assert not view.link_target_at_cursor()
    qtbot.keyClicks(view, "Another")
    assert not view.link_target_at_cursor()
    view.setTextCursor(view.document().find("Visible"))
    assert view.link_target_at_cursor() == "Visible"
    assert writing.get_wiki_text() == source.replace("Hidden", "Another")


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

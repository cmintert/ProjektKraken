"""Verify semantic native formatting and keyboard ownership on isolated views."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextFormat, QTextListFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTextEdit

from src.core.theme_manager import ThemeManager
from src.gui.widgets.prose_adapter import ProseAdapter
from src.gui.widgets.wiki_link_presentation import LinkPresentation

pytestmark = pytest.mark.ci_fast


@pytest.fixture
def editor(qtbot, init_theme_manager):
    def create(source):
        view = QTextEdit()
        qtbot.addWidget(view)
        view.resize(268, 220)

        def resolver(target):
            assert target == "id:a"
            return LinkPresentation("link_entity", "Entity: Moon", True)

        adapter = ProseAdapter(view, source, resolver)
        view.show()
        return adapter

    return create


def test_nested_lists_and_quotes_use_native_semantics(editor):
    adapter = editor(
        "3) First\n   - **Child**\n   - [[id:a|Moon]]\n4) Last\n\n> Quoted\n> > Nested"
    )
    doc = adapter.view.document()
    assert adapter.session.view.rich and adapter.view.tabChangesFocus()
    parent = doc.find("First").currentList()
    child = doc.find("Child").currentList()
    assert parent.format().start() == 3 and parent.format().numberSuffix() == ")"
    assert parent.count() == 2 and parent.itemText(doc.find("Last").block()) == "4)"
    assert child.count() == 2 and child.format().indent() == 2
    assert child.format().style() == QTextListFormat.Style.ListDisc
    assert doc.find("Child").charFormat().fontWeight() >= 700
    assert doc.find("Moon").charFormat().anchorHref() == "id:a"
    assert doc.find("Quoted").blockFormat().indent() == 1
    assert (
        doc.find("Nested")
        .blockFormat()
        .intProperty(QTextFormat.Property.BlockQuoteLevel)
        == 2
    )


def test_continuation_does_not_increment_list_counter(editor):
    adapter = editor("7. First\n   details\n\n   More\n8. Next")
    doc = adapter.view.document()
    assert doc.find("First").currentList().count() == 2
    assert doc.find("details").currentList() is None
    assert doc.find("More").blockFormat().indent() == 1
    assert doc.find("Next").currentList().itemText(doc.find("Next").block()) == "8."


def test_enter_promote_demote_history(editor):
    adapter = editor("- First\n- Moon")
    view = adapter.view
    view.moveCursor(QTextCursor.MoveOperation.End)
    ctrl = Qt.KeyboardModifier.ControlModifier
    QTest.keyClick(view, Qt.Key.Key_BracketRight, ctrl)
    assert view.textCursor().currentList().format().indent() == 2
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert view.textCursor().currentList().count() == 2
    QTest.keyClicks(view, "Next")
    assert adapter.session.document.current.source == "- First\n  - Moon\n  - Next"
    QTest.keyClick(view, Qt.Key.Key_BracketLeft, ctrl)
    assert adapter.session.document.current.source == "- First\n  - Moon\n- Next"
    QTest.keyClick(view, Qt.Key.Key_Z, ctrl)
    assert view.textCursor().currentList().format().indent() == 2
    QTest.keyClick(view, Qt.Key.Key_Y, ctrl)
    assert view.textCursor().currentList().format().indent() == 1


def test_code_and_external_link_are_not_wikilinks(editor, qapp):
    adapter = editor(
        "🌒 [[id:a|Moon]] and [Guide](https://example.org) with `[[Moon]]`"
    )
    view = adapter.view
    manager = ThemeManager()
    original = manager.current_theme_name
    try:
        for theme in ("light_mode", "dark_mode"):
            manager.set_theme(theme, persist=False)
            qapp.processEvents()
            doc = view.document()
            assert doc.find("Guide").charFormat().anchorHref() == "https://example.org"
            assert doc.find("Guide").charFormat().toolTip() == "https://example.org"
            assert doc.find("Moon").charFormat().toolTip() == "Entity: Moon"
            literal = doc.find("[[Moon]]").charFormat()
            assert literal.fontFixedPitch() and not literal.isAnchor()
    finally:
        manager.set_theme(original, persist=False)
    view.setTextCursor(view.document().find("Guide"))
    QTest.keyClicks(view, "Read")
    assert "[Read](https://example.org)" in adapter.session.document.current.source
    adapter.command(lambda: adapter.session.switch(False))
    adapter.command(lambda: adapter.session.switch(True))
    assert view.textCursor().position() == view.document().find("Read").selectionEnd()


def test_enter_quote_to_body_and_undo(editor):
    adapter = editor("> First")
    view = adapter.view
    view.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert view.textCursor().blockFormat().indent() == 1
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert view.textCursor().blockFormat().indent() == 0
    QTest.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert adapter.session.document.current.source == "> First\n> "
    assert view.textCursor().blockFormat().indent() == 1

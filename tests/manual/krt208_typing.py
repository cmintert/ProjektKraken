"""Time production description keys through Qt event delivery and offscreen paint."""

from statistics import median
from time import perf_counter

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest

from src.core.markdown_prose import ProseProjection
from src.gui.widgets.wiki_text_edit import WikiTextEdit


@pytest.mark.parametrize("regions", [15, 150, 500])
@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("source_mode", [False, True])
def test_typing(
    qapp, qtbot, init_theme_manager, record_property, regions, first, source_mode
):
    source = "\n\n".join(
        f"## Region {i}\n\nThe night sky over **Port** and [[id:moon|Moon]] is clear."
        "\n\nThe city remembers every oath."
        for i in range(regions)
    )
    writing = WikiTextEdit(source_first=True)
    qtbot.addWidget(writing)
    writing.resize(640, 480)
    writing.show()
    view = writing.editor
    view.setFocus()
    writing.load_description("one", source)
    if source_mode:
        writing.toggle_view_mode()
    if first:
        cursor = view.document().find("every oath.")
        cursor.clearSelection()
        view.setTextCursor(cursor)
    else:
        view.moveCursor(QTextCursor.MoveOperation.End)
    qapp.processEvents()
    samples = []
    phrase = " A new line, here."
    for key in phrase:
        start = perf_counter()
        QTest.keyClicks(view, key)
        qapp.processEvents()
        samples.append(1000 * (perf_counter() - start))
    expected = (
        source.replace("oath.", "oath." + phrase, 1) if first else source + phrase
    )
    assert writing.get_wiki_text() == expected
    session = view.prose.session
    assert session.view == ProseProjection.build(
        session.document.current, rich=not source_mode
    )
    assert view.toPlainText() == session.view.text
    view.undo()
    assert writing.get_wiki_text() == source
    record_property("characters", len(source))
    record_property("median_ms", round(median(samples), 3))
    record_property("worst_ms", round(max(samples), 3))

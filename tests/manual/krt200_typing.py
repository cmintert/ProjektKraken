"""Time the Phase 2 classified path and check every key against a fresh view."""

from statistics import median
from time import perf_counter

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTextEdit

from src.core.markdown_prose import ProseProjection
from src.gui.widgets.prose_adapter import ProseAdapter
from src.gui.widgets.wiki_link_presentation import resolve_link_presentation


@pytest.mark.parametrize("copies", [1, 20, 100])
def test_classified_typing(qtbot, init_theme_manager, copies, record_property):
    source = (
        "# Heading 🌒\n\n"
        "A plain sentence\n\n"
        "**Bold** and *italic* with [[id:42|Moon]]\n\n"
    ) * copies
    view = QTextEdit()
    qtbot.addWidget(view)
    adapter = ProseAdapter(
        view, source, lambda target: resolve_link_presentation(target, [], None)
    )
    cursor = view.document().find("plain")
    cursor.setPosition(cursor.selectionStart() + 2)
    view.setTextCursor(cursor)
    samples = []
    for key in "abcdefghijk":
        start = perf_counter()
        QTest.keyClicks(view, key)
        samples.append(1000 * (perf_counter() - start))
        revision = adapter.session.document.current
        assert "parsed" not in vars(revision)
        assert adapter.session.view == ProseProjection.build(revision)
        html = view.toHtml()
        position = view.textCursor().position()
        adapter.command(lambda: adapter.session.switch(False))
        adapter.command(lambda: adapter.session.switch(True))
        assert view.toHtml() == html
        assert view.textCursor().position() == position
    record_property("characters", len(source))
    record_property("median_ms", round(median(samples), 3))

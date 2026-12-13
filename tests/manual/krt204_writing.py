"""Reproduce the production writing viewport with the reported Markdown sample."""

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from src.core.settings_registry import DUOSPACE_FONT_CHOICE
from src.gui.widgets.wiki_text_edit import WikiTextEdit

SAMPLE = """# The Northern Kingdom

The kingdom was founded by **Queen Eleanor**.

## Major cities

- Highcastle
- Silverport
- Northwatch

> The crown remembers every oath.

| City | Population |
| :--- | ---: |
| Highcastle | 12000 |
| Silverport | 8500 |"""


@pytest.mark.parametrize("theme", ["dark_mode", "light_mode"])
@pytest.mark.parametrize("width", [702, 352])
def test_capture_writing(qtbot, isolated_theme_manager, theme, width):
    isolated_theme_manager.set_theme(theme, persist=False)
    writing = WikiTextEdit(source_first=True)
    qtbot.addWidget(writing)
    writing.apply_description_font(DUOSPACE_FONT_CHOICE)
    writing.load_description("example", SAMPLE)
    view = writing.editor
    view.setFixedSize(width, 628)
    writing.show()
    qtbot.wait(80)
    output = Path("artifacts/krt204")
    output.mkdir(parents=True, exist_ok=True)
    image = QImage(view.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(isolated_theme_manager.get_theme()["surface"]))
    view.render(image)
    assert image.save(str(output / f"{theme}-{width}.png"))
    assert writing.get_wiki_text() == SAMPLE
    assert not view._history.can_undo()
    assert view.horizontalScrollBar().maximum() == 0
    _check_grid(image, isolated_theme_manager.get_theme())


def _check_grid(image, theme):
    """Count long rules in the composed viewport, including any overlay."""
    border = QColor(theme["action_secondary_normal_border"]).rgb()
    rows = [
        y
        for y in range(image.height())
        if sum(image.pixel(x, y) == border for x in range(image.width()))
        > image.width() / 2
    ]
    assert len(rows) == 4, rows
    columns = [
        x
        for x in range(image.width())
        if sum(image.pixel(x, y) == border for y in range(image.height()))
        > (rows[-1] - rows[0]) * 0.7
    ]
    assert len(columns) == 3, columns
    assert all(image.pixel(x, y) == border for x in columns for y in rows)

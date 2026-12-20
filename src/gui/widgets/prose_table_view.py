"""Materialize mapped cells as native Qt frames without changing cursor offsets."""

from itertools import groupby

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QKeyEvent,
    QTextCharFormat,
    QTextCursor,
    QTextFrameFormat,
    QTextLength,
    QTextTableFormat,
)
from PySide6.QtWidgets import QTextEdit

from src.core.markdown_prose import ProseProjection
from src.core.theme_manager import ThemeManager


def build_tables(
    cursor: QTextCursor,
    projection: ProseProjection,
    body_font: QTextCharFormat | None = None,
) -> None:
    """Replace the separator characters with Qt frames of equal UTF-16 length."""
    blanks = {run.visual for run in projection.runs if run.blank}
    groups = groupby(projection.runs, key=lambda r: r.cell.table if r.cell else None)
    for index, group in groups:
        if index is None:
            continue
        runs = list(group)
        first = runs[0].cell
        assert first
        cursor.setPosition(projection.offsets.to_utf16(runs[0].visual - 1))
        cursor.setPosition(
            projection.offsets.to_utf16(runs[-1].stop + 1),
            QTextCursor.MoveMode.KeepAnchor,
        )
        cursor.removeSelectedText()
        fmt = QTextTableFormat()
        # Qt normally absorbs the empty paragraph beside a frame into its edge.
        if blanks and body_font:
            height = QFontMetricsF(body_font.font()).height()
            if runs[0].visual - 1 in blanks:
                fmt.setTopMargin(height)
            if runs[-1].stop + 1 in blanks:
                fmt.setBottomMargin(height)
        fmt.setHeaderRowCount(1)
        fmt.setCellPadding(8)
        fmt.setCellSpacing(0)
        fmt.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
        fmt.setBorder(1)
        fmt.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        fmt.setBorderCollapse(True)
        fmt.setBorderBrush(
            QColor(ThemeManager().get_theme()["action_secondary_normal_border"])
        )
        table = cursor.insertTable(first.rows, first.columns, fmt)
        for cell, fragments in groupby(runs, key=lambda r: r.cell):
            assert cell
            parts = list(fragments)
            text = projection.text[parts[0].visual : parts[-1].stop]
            target = table.cellAt(cell.row, cell.column)
            fmt_cell = target.format()
            fmt_cell.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignMiddle)
            target.setFormat(fmt_cell)
            target.firstCursorPosition().insertText(text)


def navigate_cell(view: QTextEdit, event: QKeyEvent) -> bool:
    """Tab traverses cells, Enter moves down and edge keys leave the frame."""
    cursor = view.textCursor()
    table = cursor.currentTable()
    if not table or event.modifiers() & ~Qt.KeyboardModifier.ShiftModifier:
        return False
    key = event.key()
    current = table.cellAt(cursor)
    width = table.columns()
    index = current.row() * width + current.column()
    if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        index += width
    elif key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
        backwards = (
            key == Qt.Key.Key_Backtab
            or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        )
        index += -1 if backwards else 1
    else:
        return False
    if 0 <= index < table.rows() * width:
        cursor = table.cellAt(index // width, index % width).firstCursorPosition()
    else:
        cursor.setPosition(
            table.firstPosition() - 1 if index < 0 else table.lastPosition() + 1
        )
    view.setTextCursor(cursor)
    event.accept()
    return True

"""Transient paragraph and scrolling behavior for the active writing surface."""

from __future__ import annotations

from collections.abc import Iterator
from math import ceil

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import (
    QInputMethodEvent,
    QKeyEvent,
    QTextBlock,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QApplication, QTextEdit

from src.core.markdown_content import parse_content
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.wiki_text_edit import WikiTextEditView

_CARET_KEYS = {
    Qt.Key.Key_Left,
    Qt.Key.Key_Right,
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_Home,
    Qt.Key.Key_End,
}
_EDIT_KEYS = {
    Qt.Key.Key_Return,
    Qt.Key.Key_Enter,
    Qt.Key.Key_Backspace,
    Qt.Key.Key_Delete,
}
_BROWSE_EVENTS = {
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseButtonDblClick,
    QEvent.Type.Wheel,
}
_SOURCE_UNITS = {"paragraph_open", "heading_open", "fence", "code_block", "html_block"}


def _writing_input(event: QKeyEvent) -> bool:
    modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    if event.key() in _CARET_KEYS:
        return modifiers == Qt.KeyboardModifier.NoModifier
    if modifiers & (
        Qt.KeyboardModifier.ControlModifier
        | Qt.KeyboardModifier.AltModifier
        | Qt.KeyboardModifier.MetaModifier
    ):
        return False
    return event.key() in _EDIT_KEYS or event.text().isprintable()


class FocusWritingEffects(QObject):
    """Apply display effects without editing the shared document."""

    def __init__(self, editor: WikiTextEditView, parent: QObject) -> None:
        """Watch input and layout for one Focus writing session."""
        super().__init__(parent)
        self.editor = editor
        self.paragraph_enabled = False
        self.scrolling_enabled = False
        self.following_caret = False
        self._scroll_policy = editor.verticalScrollBarPolicy()
        self._source_units: list[tuple[int, int]] | None = None
        self._source_mode = not editor.acceptRichText()
        self._document: QTextDocument = editor.document()
        self._pending_center: tuple[int, int] | None = None
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.timeout.connect(self._draw_paragraph_focus)
        self._center = QTimer(self)
        self._center.setSingleShot(True)
        self._center.timeout.connect(self._center_caret)
        self._watched = (editor, editor.viewport(), editor.verticalScrollBar())
        for widget in self._watched:
            widget.installEventFilter(self)
        self._editor_connections = (
            editor.cursorPositionChanged.connect(self.refresh),
            editor.cursorPositionChanged.connect(self.follow_cursor),
            editor.selectionChanged.connect(self.refresh),
            editor.verticalScrollBar().valueChanged.connect(self.refresh),
            editor.verticalScrollBar().rangeChanged.connect(self._layout_changed),
            editor.verticalScrollBar().actionTriggered.connect(self.cancel_centering),
            editor.document_replacing.connect(self._before_document_change),
            editor.view_mode_changed.connect(self._bind_document),
        )
        self._document_connection = self._document.contentsChange.connect(
            self._text_edited
        )

    def close(self) -> None:
        """Detach while the editor and its document are still live."""
        self._refresh.stop()
        self.set_typewriter_scrolling(False)
        # A connection handle can already be invalid if its sender was destroyed.
        QObject.disconnect(self._document_connection)
        for connection in self._editor_connections:
            QObject.disconnect(connection)
        for widget in self._watched:
            widget.removeEventFilter(self)
        self.editor.set_paragraph_selections([])

    def set_paragraph_focus(self, enabled: bool) -> None:
        """Show or remove the paragraph effect."""
        self.paragraph_enabled = enabled
        if enabled:
            self.refresh()
        else:
            self._refresh.stop()
            self.editor.set_paragraph_selections([])

    def set_typewriter_scrolling(self, enabled: bool) -> None:
        """Center the current line and allow blank space at either document edge."""
        if self.scrolling_enabled == enabled:
            return
        self.scrolling_enabled = enabled
        self.cancel_centering()
        if enabled:
            # A changing scrollbar width would relayout the document and reset
            # its range while the caret is being positioned.
            self.editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            self.following_caret = True
            self._center.start()
        else:
            self.editor.setVerticalScrollBarPolicy(self._scroll_policy)
            height = ceil(self.editor.document().size().height())
            self.editor.verticalScrollBar().setRange(
                0, max(0, height - self.editor.viewport().height())
            )

    def refresh(self) -> None:
        """Coalesce updates until Qt has laid out the viewport."""
        if self.paragraph_enabled:
            self._refresh.start()

    def cancel_centering(self) -> None:
        """Leave scrolling to the action that superseded writing input."""
        self._center.stop()
        self._pending_center = None
        self.following_caret = False

    def follow_cursor(self) -> None:
        """Center after a caret move, including jumps from editor commands."""
        if self.scrolling_enabled:
            self.following_caret = True
            self._pending_center = None
            self._center.start()

    def _layout_changed(self) -> None:
        # Qt can restore the native range after a deferred document relayout.
        if self.following_caret:
            self.follow_cursor()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Observe the input source without consuming the editor event."""
        kind = event.type()
        if kind in _BROWSE_EVENTS:
            self.cancel_centering()
        elif (
            kind == QEvent.Type.MouseButtonRelease and watched is self.editor.viewport()
        ):
            self.follow_cursor()
        elif kind == QEvent.Type.Resize:
            self.refresh()
            if watched is self.editor.viewport():
                self._layout_changed()
        elif kind == QEvent.Type.Show and watched is self.editor:
            if self.scrolling_enabled:
                self.following_caret = True
                self._center.start()
        elif watched is self.editor:
            if isinstance(event, QKeyEvent) and kind == QEvent.Type.KeyPress:
                self._observe_input(_writing_input(event))
            elif isinstance(event, QInputMethodEvent):
                self._observe_input(
                    bool(event.commitString() or event.replacementLength())
                )
        return False

    def _popup_is_open(self) -> bool:
        completer = self.editor._completer
        popup = completer.popup() if completer is not None else None
        return QApplication.activePopupWidget() is not None or (
            popup is not None and popup.isVisible()
        )

    def _observe_input(self, writing: bool) -> None:
        if self.scrolling_enabled and writing and not self._popup_is_open():
            self.following_caret = True
            self._pending_center = (
                self.editor.textCursor().position(),
                self._document.revision(),
            )
            self._center.start()

    def _center_caret(self) -> None:
        previous, self._pending_center = self._pending_center, None
        cursor = self.editor.textCursor()
        if (
            not self.scrolling_enabled
            or (previous is not None and not self.editor.hasFocus())
            or previous == (cursor.position(), self._document.revision())
        ):
            return
        bar = self.editor.verticalScrollBar()
        midpoint = self.editor.viewport().rect().center().y()
        target = bar.value() + self.editor.cursorRect().center().y() - midpoint
        height = ceil(self._document.size().height())
        bar.setRange(-midpoint, max(0, height - midpoint))
        bar.setValue(target)

    def _before_document_change(self) -> None:
        self.cancel_centering()
        self._refresh.stop()
        self._source_units = None
        self.editor.set_paragraph_selections([])

    def _bind_document(self, mode: str) -> None:
        current = self.editor.document()
        if self._document is not current:
            QObject.disconnect(self._document_connection)
            self._document = current
            self._document_connection = current.contentsChange.connect(
                self._text_edited
            )
        self._source_mode = mode == "source"
        if self.scrolling_enabled:
            self.following_caret = True
            self._center.start()
        self.refresh()

    def _text_edited(self, _position: int, removed: int, added: int) -> None:
        if removed or added:
            self._source_units = None
            self.refresh()
            self.follow_cursor()

    def _source_unit(self, line: int) -> tuple[int, int]:
        if self._source_units is None:
            tokens = parse_content(self.editor.toPlainText()).tokens
            self._source_units = [
                (token.map[0], token.map[1])
                for token in tokens
                if token.map is not None and token.type in _SOURCE_UNITS
            ]
        return min(
            (unit for unit in self._source_units if unit[0] <= line < unit[1]),
            key=lambda unit: unit[1] - unit[0],
            default=(line, line + 1),
        )

    def _visible_blocks(self) -> Iterator[QTextBlock]:
        viewport = self.editor.viewport()
        cursor = self.editor.cursorForPosition(QPoint(0, 0))
        table = cursor.currentTable()
        block = cursor.block()
        if table is not None:
            row = table.cellAt(cursor).row()
            block = table.cellAt(row, 0).firstCursorPosition().block()
        layout = self._document.documentLayout()
        scroll = self.editor.verticalScrollBar().value()
        bottom = scroll + viewport.height()
        while block.isValid():
            rect = layout.blockBoundingRect(block)
            if rect.top() > bottom:
                cursor = QTextCursor(block)
                table = cursor.currentTable()
                if table is None:
                    break
                first = table.cellAt(table.cellAt(cursor).row(), 0)
                if (
                    layout.blockBoundingRect(first.firstCursorPosition().block()).top()
                    > bottom
                ):
                    break
            if rect.bottom() >= scroll and rect.top() <= bottom:
                yield block
            block = block.next()

    def _draw_paragraph_focus(self) -> None:
        caret = self.editor.textCursor()
        active = caret.block().blockNumber()
        first, end = (
            self._source_unit(active) if self._source_mode else (active, active + 1)
        )
        table = caret.currentTable()
        row = table.cellAt(caret).row() if table is not None else -1
        fmt = QTextCharFormat()
        fmt.setForeground(StyleHelper.focus_prose_color())
        selections: list[QTextEdit.ExtraSelection] = []
        for block in self._visible_blocks():
            if first <= block.blockNumber() < end:
                continue
            cursor = QTextCursor(block)
            if table is not None and cursor.currentTable() is table:
                cell = table.cellAt(cursor)
                if cell.row() <= row < cell.row() + cell.rowSpan():
                    continue
            selections.extend(self._dim_fragments(block, caret, fmt))
        self.editor.set_paragraph_selections(selections)

    @staticmethod
    def _dim_fragments(
        block: QTextBlock, caret: QTextCursor, fmt: QTextCharFormat
    ) -> Iterator[QTextEdit.ExtraSelection]:
        left, right = caret.selectionStart(), caret.selectionEnd()
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            iterator += 1
            if not fragment.isValid() or fragment.charFormat().isAnchor():
                continue
            start = fragment.position()
            end = start + fragment.length()
            spans = (
                ((start, min(left, end)), (max(right, start), end))
                if (caret.hasSelection() and start < right and left < end)
                else ((start, end),)
            )
            for start, end in spans:
                if start >= end:
                    continue
                cursor = QTextCursor(block)
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                selection = QTextEdit.ExtraSelection()
                setattr(selection, "cursor", cursor)
                setattr(selection, "format", fmt)
                yield selection

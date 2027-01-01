"""Local, reversible linking of prose to existing entries."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import shiboken6
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QHideEvent,
    QKeyEvent,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.core.theme_manager import ThemeManager
from src.core.wiki_ast import NodeType, WikiASTParser, WikiNode
from src.core.wiki_markdown_grammar import requires_source_mode
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.standard_buttons import StandardButton as QPushButton

if TYPE_CHECKING:
    from src.gui.widgets.wiki_text_edit import WikiTextEditView


class EntryLinkPicker(QFrame):
    """Search identity-bearing snapshots without changing the writer's document."""

    chosen = Signal(str)
    cancelled = Signal()

    def __init__(
        self, view: QWidget, items: list[tuple[str, str, str]], search: str
    ) -> None:
        """Build a compact popup with explicit selection and acceptance."""
        super().__init__(view, Qt.WindowType.Popup)
        self.setObjectName("EntryLinkPicker")
        self._items = items
        self._accepted = False
        self._cancelled = False
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Link to an existing entry"))
        self.search = declare_inspection(
            QLineEdit(self),
            "src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-search|writing.links|help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-search",
        )
        self.search.setPlaceholderText("Search entries…")
        self.search.setAccessibleName("Search existing entries")
        self.results = declare_inspection(
            QListWidget(self),
            "src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-results|writing.links|help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-results",
        )
        self.results.setAccessibleName("Existing entries")
        self.notice = QLabel("Select an entry, then Link. No new entry is created.")
        self.notice.setWordWrap(True)
        layout.addWidget(self.search)
        layout.addWidget(self.results)
        layout.addWidget(self.notice)
        buttons = QHBoxLayout()
        self.link_button = declare_inspection(
            QPushButton("Link", self),
            "src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-link-button|writing.links|help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-self-link-button",
        )
        cancel = declare_inspection(
            QPushButton("Cancel", self),
            "src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-cancel|writing.links|help-inspect-src-gui-widgets-wiki-link-authoring-entrylinkpicker-init-cancel",
        )
        buttons.addWidget(self.link_button)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)
        self.search.textChanged.connect(self._filter)
        self.results.currentRowChanged.connect(self._update_acceptance)
        self.results.itemActivated.connect(lambda _item: self.accept_choice())
        self.search.returnPressed.connect(self.accept_choice)
        self.link_button.clicked.connect(self.accept_choice)
        cancel.clicked.connect(self.close)
        self._apply_theme()
        connect_theme(self, self._apply_theme)
        self.search.setText(search)
        self._filter(search)
        self.resize(350, 300)

    def _filter(self, text: str) -> None:
        counts = Counter(name.casefold() for _, name, _ in self._items)
        suffixes = Counter(
            (name.casefold(), item_id[-8:]) for item_id, name, _ in self._items
        )
        self.results.clear()
        for item_id, name, kind in self._items:
            if text.casefold() not in name.casefold():
                continue
            label = f"{name} · {kind.title()}"
            if counts[name.casefold()] > 1:
                suffix = item_id[-8:]
                label += (
                    f" · {item_id if suffixes[name.casefold(), suffix] > 1 else suffix}"
                )
            item = QListWidgetItem(label, self.results)
            item.setToolTip(f"{name} · {kind.title()} · {item_id}")
            item.setData(Qt.ItemDataRole.UserRole, item_id)
        self.notice.setText(
            "Select an entry, then Link. No new entry is created."
            if self.results.count()
            else "No matching entries. Try another search."
        )
        self._update_acceptance()

    def _update_acceptance(self, _row: int = -1) -> None:
        self.link_button.setEnabled(self.results.currentItem() is not None)

    def accept_choice(self) -> None:
        """Accept only an explicitly selected existing entry."""
        item = self.results.currentItem()
        if item is not None:
            self._accepted = True
            self.chosen.emit(str(item.data(Qt.ItemDataRole.UserRole)))
            self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Keep Enter/Escape owned by the local picker."""
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept_choice()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Cancel once, including a window-manager dismissal."""
        self._cancel()
        super().closeEvent(event)
        self.deleteLater()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Qt popup outside-click dismissal hides rather than always closing."""
        self._cancel()
        super().hideEvent(event)
        self.deleteLater()

    def _cancel(self) -> None:
        if not self._accepted and not self._cancelled:
            self._cancelled = True
            self.cancelled.emit()

    def _apply_theme(self, _theme: dict | None = None) -> None:
        theme = ThemeManager().get_theme()
        self.setStyleSheet(
            f"QFrame#EntryLinkPicker {{ background: {theme['surface']}; "
            f"color: {theme['text_main']}; }}"
        )
        self.search.setStyleSheet(StyleHelper.get_input_field_style())
        self.results.setStyleSheet(StyleHelper.get_list_widget_style())
        for label in self.findChildren(QLabel):
            label.setStyleSheet(f"color: {theme['text_main']};")
        for button in self.findChildren(QPushButton):
            button.setStyleSheet(StyleHelper.get_secondary_button_style())


class WikiLinkAuthoring(QObject):
    """Own a local selection snapshot while the entry picker has focus."""

    def __init__(self, view: WikiTextEditView, notice: QLabel) -> None:
        """Bind authoring to one view without services or database access."""
        super().__init__(view)
        self.view = view
        self.notice = notice
        self.picker: EntryLinkPicker | None = None
        self._document: QTextDocument | None = None
        self._text = ""
        self._anchor = 0
        self._position = 0
        self._mode = ""
        self._scroll = 0
        view.textChanged.connect(self.cancel_stale)
        view.view_mode_changed.connect(self.cancel_stale)
        view.document_replacing.connect(self._cancel_replaced)

    def cancel(self) -> None:
        """Dismiss a picker before replacing its owning authoring context."""
        if self.picker is not None:
            self.picker.close()

    def _cancel_replaced(self) -> None:
        """Explain why a picker closed when its text was replaced underneath it."""
        if self.picker is not None:
            self.picker.close()
            if not self.view.isReadOnly():
                # Redrawing the new text hides the notice, so speak afterwards.
                QTimer.singleShot(0, self, self._explain_change)

    def _explain_change(self) -> None:
        self.notice.setText(
            "The text changed while you were choosing. Select the place and try again."
        )
        self.notice.show()

    def selection_error(self) -> str:
        """Explain ranges that the existing link grammar cannot represent."""
        cursor = self.view.textCursor()
        label = cursor.selectedText()
        if any(char in label for char in "\n\r\u2028\u2029[]|"):
            return "Select words within one paragraph, without link syntax."
        if self.view.link_target_at_cursor():
            return "This text is already linked. Use Open link or Peek link."
        if self.view._view_mode == "rich":
            for position in range(cursor.selectionStart(), cursor.selectionEnd()):
                probe = QTextCursor(cursor.document())
                probe.setPosition(position)
                probe.movePosition(
                    QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor
                )
                if probe.charFormat().isAnchor():
                    return "Select text that does not already contain a link."
        elif cursor.hasSelection():
            if requires_source_mode(cursor.block().text()):
                return "Select plain words in a supported Markdown paragraph."
            ast = WikiASTParser().parse(self.view.toPlainText())
            source = self.view.toPlainText().encode("utf-16-le")
            start = len(source[: cursor.selectionStart() * 2].decode("utf-16-le"))
            end = len(source[: cursor.selectionEnd() * 2].decode("utf-16-le"))
            if not self._within_text(ast, start, end):
                return "Select the words without their Markdown formatting marks."
        return ""

    @staticmethod
    def _within_text(node: WikiNode, start: int, end: int) -> bool:
        span = node.md_span
        if node.node_type == NodeType.TEXT and span is not None:
            return span.start <= start < end <= span.end
        return any(
            WikiLinkAuthoring._within_text(child, start, end) for child in node.children
        )

    def open_picker(self) -> None:
        """Capture selection before giving focus to the entry picker."""
        view = self.view
        if view.isReadOnly() or self.picker is not None:
            return
        error = self.selection_error()
        if error:
            self.notice.setText(error)
            self.notice.show()
            return
        self.notice.hide()
        cursor = view.textCursor()
        self._document = view.document()
        self._text = view.toPlainText()
        self._anchor, self._position = cursor.anchor(), cursor.position()
        self._mode = view._view_mode
        self._scroll = view.verticalScrollBar().value()
        items = [row for row in view._completion_items if row[0]]
        picker = EntryLinkPicker(view, items, cursor.selectedText())
        self.picker = picker
        picker.chosen.connect(self._accept)
        picker.cancelled.connect(self._cancel)
        point = view.viewport().mapToGlobal(view.cursorRect().bottomLeft())
        screen = view.screen().availableGeometry()
        picker.resize(min(350, screen.width()), min(300, screen.height()))
        point.setX(
            max(screen.left(), min(point.x(), screen.right() - picker.width() + 1))
        )
        point.setY(
            max(screen.top(), min(point.y(), screen.bottom() - picker.height() + 1))
        )
        picker.move(point)
        picker.show()
        picker.search.setFocus()

    def _is_current(self) -> bool:
        """Compare the text, since recolouring links also advances Qt's revision."""
        view = self.view
        return (
            shiboken6.isValid(view)
            and not view.isReadOnly()
            and self._document is view.document()
            and self._mode == view._view_mode
            and self._text == view.toPlainText()
        )

    def _captured_cursor(self) -> QTextCursor:
        """Rebuild the selection; a redraw of the same text resets live cursors."""
        cursor = QTextCursor(self.view.document())
        cursor.setPosition(self._anchor)
        cursor.setPosition(self._position, QTextCursor.MoveMode.KeepAnchor)
        return cursor

    def cancel_stale(self) -> None:
        """Cancel after changes rather than applying to a relocated range."""
        if self.picker is not None and not self._is_current():
            self._cancel_replaced()

    def _restore(self) -> None:
        if self._is_current():
            self.view.setTextCursor(self._captured_cursor())
            self.view.verticalScrollBar().setValue(self._scroll)
            self.view.setFocus()

    def _cancel(self) -> None:
        self.picker = None
        self._restore()

    def _accept(self, item_id: str) -> None:
        self.picker = None
        row = next(
            (row for row in self.view._completion_items if row[0] == item_id), None
        )
        current = self._is_current()
        if not current or row is None:
            if not current:
                self._explain_change()
            else:
                self.notice.setText(
                    "This entry is no longer available. Choose another entry."
                )
                self.notice.show()
            self._restore()
            return
        cursor = self._captured_cursor()
        label = cursor.selectedText() if cursor.hasSelection() else row[1]
        if not label or any(char in label for char in "\n\r\u2028\u2029[]|"):
            self.notice.setText("This label cannot be represented as a wiki link.")
            self.notice.show()
            self._restore()
            return
        self.view.insert_entry_link(cursor, label, item_id, preserve_selection=True)
        self.view.setFocus()

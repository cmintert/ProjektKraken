"""Native Qt projection for source-owned Markdown editing."""

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt, Signal
from PySide6.QtGui import (
    QInputMethodEvent,
    QKeyEvent,
    QKeySequence,
    QTextCursor,
)
from PySide6.QtWidgets import QApplication, QTextEdit

from src.core.markdown_content import parse_content
from src.core.markdown_document import Selection
from src.core.markdown_html import is_safe_url
from src.core.prose_session import ProseSession
from src.core.theme_manager import ThemeManager
from src.gui.editor_typography import EditorTypography
from src.gui.utils.shortcut_manager import ShortcutManager
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.prose_format import ProseFormatter
from src.gui.widgets.prose_table_view import build_tables, navigate_cell
from src.gui.widgets.wiki_link_presentation import (
    LinkPresentation,
    WikiPresentationHighlighter,
)


class ProseAdapter(QObject):
    """Keep the editor's visual cursor separate from the canonical revision."""

    projected = Signal(bool)
    rejected = Signal(str)

    def __init__(
        self,
        view: QTextEdit,
        source: str,
        resolve: Callable[[str], LinkPresentation],
        *,
        highlighter: WikiPresentationHighlighter | None = None,
    ) -> None:
        """Bind a view, sharing an inspector's existing presentation when supplied."""
        super().__init__(view)
        self.view = view
        self.session = ProseSession(source)
        view.setUndoRedoEnabled(False)
        view.setTabChangesFocus(True)
        view.setAcceptDrops(False)
        view.setAcceptRichText(False)

        def presentation(target: str) -> LinkPresentation:
            if is_safe_url(target):
                return LinkPresentation("link_neutral", target, True)
            return resolve(target)

        self.highlighter = highlighter or WikiPresentationHighlighter(
            view.document(), presentation, ThemeManager().get_theme()
        )
        self._commands: dict[str, Callable[[], None]] = {
            ShortcutManager.UNDO.sequence: lambda: self.session.travel(),
            ShortcutManager.REDO.sequence: lambda: self.session.travel(redo=True),
            ShortcutManager.FORMAT_BOLD.sequence: lambda: self.session.emphasis(
                bold=True
            ),
            ShortcutManager.FORMAT_ITALIC.sequence: lambda: self.session.emphasis(
                bold=False
            ),
            ShortcutManager.FORMAT_BODY.sequence: lambda: self.session.heading(0),
            ShortcutManager.FORMAT_H1.sequence: lambda: self.session.heading(1),
            ShortcutManager.FORMAT_H2.sequence: lambda: self.session.heading(2),
            ShortcutManager.FORMAT_H3.sequence: lambda: self.session.heading(3),
            ShortcutManager.OUTLINE_DEMOTE.sequence: lambda: self.session.indent(),
            ShortcutManager.OUTLINE_PROMOTE.sequence: lambda: self.session.indent(
                outdent=True
            ),
        }
        self._render()
        view.cursorPositionChanged.connect(self._sync_navigation)
        view.installEventFilter(self)
        view.textChanged.connect(self._unowned_change)
        connect_theme(view, self._theme_changed)

    def _sync_navigation(self) -> None:
        inside = (
            self.session.view.rich and self.view.textCursor().currentTable() is not None
        )
        self.view.setProperty("descriptionTableNavigation", inside)

    def _theme_changed(self, *_: object) -> None:
        self._capture()
        self.highlighter.theme = ThemeManager().get_theme()
        self._render()

    def _unowned_change(self) -> None:
        if self.view.toPlainText() != self.session.view.text:
            self._render()
            self.rejected.emit("Use a source edit for this input")

    def _capture(self) -> None:
        cursor = self.view.textCursor()
        offsets = self.session.view.offsets
        self.session.selection = Selection(
            offsets.from_utf16(cursor.anchor()), offsets.from_utf16(cursor.position())
        )

    def _restore(self) -> None:
        span = self.session.selection
        offsets = self.session.view.offsets
        cursor = self.view.textCursor()
        cursor.setPosition(offsets.to_utf16(span.anchor))
        cursor.setPosition(
            offsets.to_utf16(span.position), QTextCursor.MoveMode.KeepAnchor
        )
        self.view.setTextCursor(cursor)

    def _render(self) -> None:
        projection = self.session.view
        scroll = self.view.verticalScrollBar().value()
        formatter = ProseFormatter(
            EditorTypography.from_theme(self.highlighter.theme),
            self.highlighter.presentation,
        )
        with QSignalBlocker(self.view):
            self.highlighter.rich = projection.rich
            QTextEdit.setPlainText(self.view, projection.text)
            cursor = QTextCursor(self.view.document())
            cursor.beginEditBlock()
            build_tables(cursor, projection)
            for run in projection.runs:
                cursor.setPosition(projection.offsets.to_utf16(run.visual))
                if cursor.atBlockStart():
                    formatter.block(cursor, run)
                cursor.setPosition(
                    projection.offsets.to_utf16(run.stop),
                    QTextCursor.MoveMode.KeepAnchor,
                )
                fmt = formatter.characters(run)
                if cursor.hasSelection():
                    cursor.setCharFormat(fmt)
                else:
                    # Empty paragraphs inherit the previous view's insertion
                    # format unless their block format is explicitly reset.
                    cursor.setBlockCharFormat(fmt)
            cursor.endEditBlock()
            self.has_quotes = formatter.has_quotes
            self._restore()
            self.view.verticalScrollBar().setValue(scroll)
        self._sync_navigation()
        self.projected.emit(projection.rich)

    def command(self, operation: Callable[[], None]) -> None:
        """Invoke a formatting, mode or history command at the current selection."""
        if not self.view.isEnabled() or self.view.isReadOnly():
            return
        self._capture()
        try:
            operation()
        except ValueError as error:
            self.rejected.emit(str(error))
            return
        self._render()

    def insert(self, text: str) -> None:
        """Replace a visual selection. Mirror safe local input in place."""
        if not self.view.isEnabled() or self.view.isReadOnly():
            return
        self._capture()
        try:
            local = self.session.type_text(text)
        except ValueError as error:
            self.rejected.emit(str(error))
            return
        if local:
            with QSignalBlocker(self.view):
                self.view.insertPlainText(text)
            self.projected.emit(True)
        else:
            self._render()
        self.view.ensureCursorVisible()

    def paste(self, text: str) -> None:
        """Paste actual tables as blocks, flatten multiline input inside cells."""
        if (
            self.session.view.rich
            and not self.view.textCursor().currentTable()
            and "|" in text
            and any(t.type == "table_open" for t in parse_content(text).tokens)
        ):
            self.command(lambda: self.session.tables.insert(text))
        else:
            self.insert(text)

    def _delete(self, backward: bool) -> None:
        cursor = self.view.textCursor()
        if not cursor.hasSelection():
            if backward and cursor.atBlockStart() and self.session.view.rich:
                self._capture()
                block = self.session.view.run_at(self.session.selection.position).block
                if block.quote or (block.depth and not cursor.block().text()):
                    self.command(self.session.leave_block)
                    return
            if cursor.currentTable() and (
                cursor.atBlockStart() if backward else cursor.atBlockEnd()
            ):
                return
            step = QTextCursor.MoveOperation
            if not cursor.movePosition(
                step.PreviousCharacter if backward else step.NextCharacter,
                QTextCursor.MoveMode.KeepAnchor,
            ):
                return
            self.view.setTextCursor(cursor)
        self.insert("")

    def _key(self, event: QKeyEvent) -> bool:
        if navigate_cell(self.view, event):
            return True
        shortcut = QKeySequence(event.keyCombination()).toString(
            QKeySequence.SequenceFormat.PortableText
        )
        if shortcut in self._commands:
            self.command(self._commands[shortcut])
        elif event.matches(QKeySequence.StandardKey.Paste):
            text = QApplication.clipboard().text()
            if text:
                self.paste(text)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.insert("\n")
        elif event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self._delete(event.key() == Qt.Key.Key_Backspace)
        elif (
            event.text()
            and event.text().isprintable()
            and not event.modifiers()
            & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            self.insert(event.text())
        else:
            return False
        return True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Retain Qt focus navigation and transient input method composition."""
        if (
            watched is not self.view
            or self.view.isReadOnly()
            or not self.view.isEnabled()
        ):
            return False
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            return self._key(event)
        if isinstance(event, QInputMethodEvent) and event.commitString():
            if (
                event.replacementLength()
                or event.replacementStart()
                or event.preeditString()
            ):
                self.rejected.emit("Unsupported composition replacement")
                return True
            self.view.inputMethodEvent(QInputMethodEvent("", []))
            self.insert(event.commitString())
            return True
        return False

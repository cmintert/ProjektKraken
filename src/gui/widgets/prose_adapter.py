"""Isolated native adapter for exercising source-first prose before migration.

No inspector installs this adapter. Its host supplies commands, link resolution
and mode/error feedback. The QTextEdit is a projection owned by this adapter.
"""

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt, Signal
from PySide6.QtGui import (
    QFont,
    QInputMethodEvent,
    QKeyEvent,
    QKeySequence,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import QApplication, QTextEdit

from src.core.markdown_document import Selection
from src.core.prose_session import ProseSession
from src.core.theme_manager import ThemeManager
from src.gui.editor_typography import EditorTypography
from src.gui.utils.shortcut_manager import ShortcutManager
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.wiki_link_presentation import (
    LinkPresentation,
    WikiPresentationHighlighter,
)


class ProseAdapter(QObject):
    """Keep the editor's visual cursor separate from the canonical revision."""

    projected = Signal(bool)
    rejected = Signal(str)

    def __init__(
        self, view: QTextEdit, source: str, resolve: Callable[[str], LinkPresentation]
    ) -> None:
        """Bind an isolated view. Only explicit commands can change the source."""
        super().__init__(view)
        self.view = view
        self.session = ProseSession(source)
        view.setUndoRedoEnabled(False)
        view.setTabChangesFocus(True)
        view.setAcceptDrops(False)
        view.setAcceptRichText(False)
        self.highlighter = WikiPresentationHighlighter(
            view.document(), resolve, ThemeManager().get_theme()
        )
        self._commands = {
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
        }
        self._render()
        view.installEventFilter(self)
        view.textChanged.connect(self._unowned_change)
        connect_theme(view, self._theme_changed)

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
        typography = EditorTypography.from_theme(self.highlighter.theme)
        with QSignalBlocker(self.view):
            self.highlighter.rich = projection.rich
            self.highlighter.font_family = typography.primary_font_family
            self.view.setPlainText(projection.text)
            cursor = QTextCursor(self.view.document())
            cursor.beginEditBlock()
            for run in projection.runs:
                cursor.setPosition(projection.offsets.to_utf16(run.visual))
                if cursor.atBlockStart():
                    block = QTextBlockFormat()
                    block.setHeadingLevel(run.level)
                    top, bottom = typography.block_margins(run.level)
                    block.setTopMargin(top)
                    block.setBottomMargin(bottom)
                    block.setLineHeight(
                        typography.line_height_percent,
                        QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
                    )
                    cursor.setBlockFormat(block)
                cursor.setPosition(
                    projection.offsets.to_utf16(run.stop),
                    QTextCursor.MoveMode.KeepAnchor,
                )
                fmt = QTextCharFormat()
                fmt.setFontPointSize(typography.point_size(run.level))
                fmt.setFontItalic(run.italic)
                if run.bold or run.level:
                    fmt.setFontWeight(
                        QFont.Weight.Bold if run.bold else QFont.Weight.DemiBold
                    )
                if run.link:
                    fmt.setAnchor(True)
                    fmt.setAnchorHref(run.link.target)
                    fmt.setToolTip(
                        self.highlighter.presentation(run.link.target).tooltip
                    )
                if cursor.hasSelection():
                    cursor.setCharFormat(fmt)
                else:
                    # Empty paragraphs inherit the previous view's insertion
                    # format unless their block format is explicitly reset.
                    cursor.setBlockCharFormat(fmt)
            cursor.endEditBlock()
            self._restore()
            self.view.verticalScrollBar().setValue(scroll)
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

    def _delete(self, backward: bool) -> None:
        cursor = self.view.textCursor()
        if not cursor.hasSelection():
            step = QTextCursor.MoveOperation
            if not cursor.movePosition(
                step.PreviousCharacter if backward else step.NextCharacter,
                QTextCursor.MoveMode.KeepAnchor,
            ):
                return
            self.view.setTextCursor(cursor)
        self.insert("")

    def _key(self, event: QKeyEvent) -> bool:
        shortcut = QKeySequence(event.keyCombination()).toString(
            QKeySequence.SequenceFormat.PortableText
        )
        if shortcut in self._commands:
            self.command(self._commands[shortcut])
        elif event.matches(QKeySequence.StandardKey.Paste):
            text = QApplication.clipboard().text()
            if text:
                self.insert(text)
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

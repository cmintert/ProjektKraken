"""Connect the inspector's existing writing controls to one Markdown session."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData
from PySide6.QtGui import QKeyEvent, QKeySequence, QTextDocumentFragment
from PySide6.QtWidgets import QApplication

from src.core.markdown_document import Selection
from src.core.prose_session import ProseSession
from src.core.prose_transfer import clipboard_markdown, native_edit
from src.core.wiki_markdown_grammar import clipboard_html_requires_source
from src.gui.widgets.prose_adapter import ProseAdapter

if TYPE_CHECKING:
    from src.gui.widgets.markdown_controls import MarkdownControls
    from src.gui.widgets.wiki_text_edit import WikiTextEditView


class DescriptionProse(ProseAdapter):
    """Keep record identity, presentation changes and durable edits distinct."""

    view: WikiTextEditView
    controls: MarkdownControls | None = None

    def __init__(self, view: WikiTextEditView) -> None:
        """Share the live document with spell checking, Contents and Focus."""
        super().__init__(
            view, "", view.link_presentation, highlighter=view._visual_highlighter
        )
        self.record: str | None = None
        view.setAcceptRichText(True)
        self._source_requested = False
        self._mark = ""
        self._published = self.session.document.current
        self._native_range: tuple[int, int, int] | None = None
        view.document().contentsChange.connect(self._track_change)
        self.projected.connect(self._publish)

    @property
    def source(self) -> str:
        """Return the canonical Markdown without serializing Qt fragments."""
        return self.session.document.current.source

    def load(self, source: str, *, force: bool = False) -> None:
        """Keep same-record save echoes out of both history and selection."""
        if not force and source == self.source:
            return
        self.view.document_replacing.emit()
        self._mark = ""
        self.session = ProseSession(source)
        if self._source_requested:
            self.session.switch(False)
        self._published = self.session.document.current
        self._render()
        self.view.verticalScrollBar().setValue(0)

    def switch(self) -> None:
        """Allow presentation changes even when the record is read-only."""
        self.session.document.group_typing(None)
        self._mark = ""
        self._capture()
        rich = not self.session.view.rich
        try:
            self.session.switch(rich, nearest=rich)
        except ValueError as error:
            self.rejected.emit(str(error))
            return
        self._source_requested = not rich
        self._render()
        self.view.ensureCursorVisible()

    def _publish(self, rich: bool) -> None:
        view = self.view
        mode = "rich" if rich else "source"
        changed = self._published is not self.session.document.current
        self._published = self.session.document.current
        view._current_wiki_text = self.source
        if mode != view._view_mode:
            view._view_mode = mode
            view.setAcceptRichText(rich)
            view.view_mode_changed.emit(mode)
        view.cursorPositionChanged.emit()
        view.selectionChanged.emit()
        if changed:
            view.textChanged.emit()

    def selection_mime(self) -> QMimeData:
        """Publish visible text and the selected Markdown without Qt serialization."""
        self._capture()
        data = QMimeData()
        view = self.session.view
        selection = self.session.selection
        a, b = sorted((selection.anchor, selection.position))
        data.setText(view.text[a:b])
        if view.rich:
            data.setHtml(self.view.textCursor().selection().toHtml())
        markdown = clipboard_markdown(view, selection)
        data.setData("text/markdown", markdown.encode("utf-8"))
        return data

    def source_target(self, start: int, end: int) -> str:
        """Defer native caret signals until textChanged publishes the new revision."""
        if self._native_range is not None:
            return ""
        return self.session.view.source_target(start, end)

    def _track_change(self, position: int, removed: int, added: int) -> None:
        if not self.view.signalsBlocked():
            self._native_range = position, removed, added

    def _unowned_change(self) -> None:
        """Translate native cursor replacements, e.g. spelling and Source indentation."""
        change, self._native_range = self._native_range, None
        old, new = self.session.view.text, self.view.toPlainText()
        if old == new:
            return
        try:
            if change is None or self.view.isReadOnly() or not self.view.isEnabled():
                raise ValueError("This edit cannot be applied")
            span, text = native_edit(self.session.view, new, *change)
            if self.session.selection != Selection(span.position, span.anchor):
                self.session.selection = span
            self.session.replace_input(text)
        except ValueError as error:
            self._render()
            self.rejected.emit(str(error))
            return
        # The original native textChanged is still being delivered.
        self._published = self.session.document.current
        if new != self.session.view.text or self.session.view.rich:
            self._render()
        else:
            self.view._current_wiki_text = self.source

    def paste_mime(self, data: QMimeData) -> None:
        """Prefer exact Markdown and preserve unsupported clipboard HTML."""
        if data.hasFormat("text/markdown"):
            try:
                markdown = bytes(data.data("text/markdown").data()).decode("utf-8")
            except UnicodeDecodeError:
                pass
            else:
                cursor = self.view.textCursor()
                if cursor.hasSelection() or cursor.currentTable():
                    self.command(lambda: self.session.paste_markdown(markdown))
                else:
                    self.paste(markdown)
                return
        if (
            data.hasHtml()
            and self.session.view.rich
            and not self.view.textCursor().currentTable()
        ):
            if clipboard_html_requires_source(data.html()):
                self.insert(data.html())
            else:
                fragment = QTextDocumentFragment.fromHtml(data.html())
                self.paste(fragment.toMarkdown().rstrip("\n"))
        elif data.hasText():
            self.paste(data.text())
        elif data.hasHtml():
            self.insert(data.html())

    def format_command(self, operation: Callable[[ProseSession], None]) -> None:
        """Run formatting without switching the visible mode or losing focus."""
        self.command(lambda: self.session.formatted(operation))
        self.view.setFocus()

    def emphasis(self, *, bold: bool) -> None:
        """Toggle a selection or arm the next word without storing empty marks."""
        if self.view.isReadOnly():
            return
        if self.view.textCursor().hasSelection():
            self._mark = ""
            self.format_command(lambda session: session.emphasis(bold=bold))
        else:
            mark = "**" if bold else "*"
            self._mark = "" if self._mark == mark else mark

    def _key(self, event: QKeyEvent) -> bool:
        document = self.session.document
        base = document.current
        typing = event.text().isprintable() and bool(event.text())
        if not typing:
            document.group_typing(None)
            self._mark = ""
        if self._mark and typing and not event.text().isspace():
            mark, self._mark = self._mark, ""
            self.format_command(
                lambda session: session.start_emphasis(mark, event.text())
            )
            return True
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste_mime(QApplication.clipboard().mimeData())
            return True
        if event.matches(QKeySequence.StandardKey.Cut):
            self.view.cut()
            return True
        handled = super()._key(event)
        if handled and typing:
            document.group_typing(base)
        if handled and self.view._completer:
            self.view._check_for_completion()
        return handled

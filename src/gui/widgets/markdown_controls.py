"""Inline Markdown decorations and commands for description editors."""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

from PySide6.QtCore import QEvent, QObject, QRect, QSettings, QSignalBlocker, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QMouseEvent,
    QPainter,
    QRegion,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QMenu,
)

from src.core.markdown_additions import ALIASES, ICONS, Annotation
from src.core.markdown_source import original_line_starts
from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.gui.utils.help_context import declare_inspection

FOLDS = {"fixed": "", "expanded": "+", "collapsed": "-"}


class MarkdownControls(QObject):
    """Keep fold state local to the live writing surface."""

    def __init__(self, adapter: Any, menus: dict[str, QMenu]) -> None:
        """Bind the writing menus and the inline marker targets."""
        super().__init__(adapter.view)
        self.adapter = adapter
        self.view = adapter.view
        self.settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        self.headers: dict[int, Annotation] = {}
        self.overrides: dict[int, bool] = {}
        self.ends: dict[int, int] = {}
        self.owner = adapter.session
        self.view.viewport().installEventFilter(self)
        self.view.cursorPositionChanged.connect(self.reveal)
        for group, name, callback in (
            (
                "Insert",
                "Task list item",
                lambda: self.adapter.command(self.adapter.session.task),
            ),
            ("Insert", "Callout…", self.dialog),
            (
                "Format",
                "Highlight",
                lambda: self.adapter.format_command(lambda s: s.highlight()),
            ),
            ("Format", "Toggle task", self.toggle_task),
            (
                "Format",
                "Bulleted list",
                lambda: self.adapter.format_command(lambda s: s.toggle_block("-")),
            ),
            (
                "Format",
                "Numbered list",
                lambda: self.adapter.format_command(lambda s: s.toggle_block("1.")),
            ),
            (
                "Format",
                "Blockquote",
                lambda: self.adapter.format_command(lambda s: s.toggle_block(">")),
            ),
            (
                "Format",
                "Inline code",
                lambda: self.adapter.format_command(lambda s: s.inline_code()),
            ),
            ("View", "Toggle callout", self.toggle_current),
        ):
            action = menus[group].addAction(name)
            action.triggered.connect(callback)
            declare_inspection(
                action,
                "markdown-additions|writing.edit|help-inspect-markdown-additions",
            )
            menus[group].aboutToShow.connect(
                lambda a=action, g=group, n=name: a.setEnabled(
                    self.current_fold() is not None
                    if g == "View"
                    else not self.view.isReadOnly()
                    and (n != "Toggle task" or self.task_line() is not None)
                )
            )

    def dialog(self) -> None:
        """Insert a callout or edit the current header."""
        self.adapter._capture()
        session = self.adapter.session
        rev = session.document.current
        line = rev.source.count(
            "\n", 0, session.view.to_source(session.selection).position
        )
        item = next(
            (
                x
                for x in rev.parsed.annotations
                if x.first == line and x.checked is None
            ),
            None,
        )
        dialog = QDialog(self.view)
        dialog.setWindowTitle("Edit callout" if item else "Insert callout")
        form = QFormLayout(dialog)
        kinds = declare_inspection(
            QComboBox(), "callout-options|writing.edit|help-inspect-callout-options"
        )
        kinds.addItems(list(ICONS) + list(ALIASES))
        kind = (
            item.kind if item else str(self.settings.value("writing/callout", "note"))
        )
        if item and kinds.findText(kind) < 0:
            kinds.addItem(kind)
        kinds.setCurrentText(kind)
        title = declare_inspection(
            QLineEdit(item.title if item else ""),
            "callout-options|writing.edit|help-inspect-callout-options",
        )
        title.setPlaceholderText("Use type name")
        folding = declare_inspection(
            QComboBox(), "callout-options|writing.edit|help-inspect-callout-options"
        )
        for key, marker in FOLDS.items():
            folding.addItem(
                {
                    "fixed": "Always open",
                    "expanded": "Initially expanded",
                    "collapsed": "Initially collapsed",
                }[key],
                marker,
            )
        folding.setCurrentIndex(
            folding.findData(
                item.fold
                if item
                else FOLDS.get(str(self.settings.value("writing/fold", "fixed")), "")
            )
        )
        form.addRow("&Type", kinds)
        form.addRow("T&itle", title)
        form.addRow("&Folding", folding)
        buttons = declare_inspection(
            QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok
                | QDialogButtonBox.StandardButton.Cancel
            ),
            "callout-options|writing.edit|help-inspect-callout-options",
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() and self.adapter.session.document.current is rev:
            self.adapter.command(
                lambda: session.callout(
                    kinds.currentText(), folding.currentData(), title.text()
                )
            )
        dialog.deleteLater()

    def decorate(self) -> None:
        """Rebuild visual anchors after a projection change."""
        session = self.adapter.session
        self.headers.clear()
        self.ends.clear()
        if session is not self.owner:
            self.overrides.clear()
            self.owner = session
        p = session.view
        if not p.rich:
            return
        items = p.revision.parsed.annotations
        if not items and "==" not in p.text and "==" not in p.revision.source:
            return
        starts = original_line_starts(p.revision.source)
        cursor = QTextCursor(self.view.document())
        blocks: dict[int, int] = {}
        for run in p.runs:
            cursor.setPosition(p.offsets.to_utf16(run.visual))
            blocks.setdefault(bisect_right(starts, run.start) - 1, cursor.blockNumber())
            if run.marked:
                cursor.setPosition(
                    p.offsets.to_utf16(run.stop), QTextCursor.MoveMode.KeepAnchor
                )
                fmt = QTextCharFormat()
                if self.settings.value("writing/highlight", "tint") == "underline":
                    fmt.setFontUnderline(True)
                else:
                    tint = QColor(self.adapter.highlighter.theme["markdown_highlight"])
                    fmt.setBackground(tint)
                cursor.mergeCharFormat(fmt)
        for item in items:
            if item.first in blocks:
                index = blocks[item.first]
                self.headers[index] = item
                self.style(item, index, blocks)
        self.limits = {
            i: next(
                (b for line, b in blocks.items() if line >= a.limit),
                self.view.document().blockCount(),
            )
            for i, a in self.headers.items()
            if a.checked is None
        }
        self.visibility()

    def style(self, item: Annotation, index: int, blocks: dict[int, int]) -> None:
        """Apply a themed background and distinguish completed tasks."""
        theme = self.adapter.highlighter.theme
        kind = ALIASES.get(item.kind, item.kind)
        role = {
            "failure": "error",
            "bug": "error",
            "danger": "error",
            "success": "success",
            "warning": "warning",
            "question": "warning",
        }.get(kind, "info")
        tint = QColor(theme["callout_" + role])
        for line in range(item.first, item.limit):
            if line not in blocks:
                continue
            c = QTextCursor(self.view.document().findBlockByNumber(blocks[line]))
            block = c.blockFormat()
            fmt = QTextCharFormat()
            if item.checked is None:
                block.setBackground(tint)
                block.clearProperty(QTextFormat.Property.BlockQuoteLevel)
                if line > item.first:
                    block.setTopMargin(2)
                if line + 1 < item.limit:
                    block.setBottomMargin(2)
                if line == item.first:
                    block.setLeftMargin(28)
                    fmt.setFontWeight(QFont.Weight.Bold)
                    fmt.setForeground(QColor(theme["text_main"]))
            elif line == item.first:
                if lst := c.currentList():
                    lst.remove(c.block())
                block.setObjectIndex(-1)
                block.setIndent(max(1, block.indent() + 1))
                if item.checked and self.settings.value(
                    "writing/subdue", False, type=bool
                ):
                    fmt.setForeground(QColor(theme["text_dim"]))
            c.setBlockFormat(block)
            c.movePosition(
                QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor
            )
            if c.hasSelection():
                c.mergeCharFormat(fmt)

    def folded(self, index: int) -> bool:
        """Resolve the session override before the authored default."""
        return self.overrides.get(index, self.headers[index].fold == "-")

    def current_fold(self) -> int | None:
        """Locate the foldable callout around the caret."""
        pos = self.view.textCursor().blockNumber()
        return next(
            (i for i, a in self.headers.items() if a.fold and i <= pos < self.ends[i]),
            None,
        )

    def visibility(self) -> None:
        """Change block visibility without replacing source text."""
        doc = self.view.document()
        self.ends = {}
        for i, item in self.headers.items():
            if not item.fold:
                continue
            end = self.limits[i]
            self.ends[i] = end
            for n in range(i + 1, end):
                block = doc.findBlockByNumber(n)
                block.setVisible(not self.folded(i))
                block.setLineCount(int(block.isVisible()))
        if self.ends:
            doc.markContentsDirty(0, doc.characterCount())
            self.view.viewport().update()

    def reveal(self) -> None:
        """Expose hidden destinations reached by search or navigation."""
        if not self.view.textCursor().block().isVisible():
            i = self.current_fold()
            if i is not None:
                self.overrides[i] = False
                self.visibility()

    def toggle_current(self) -> None:
        """Fold or unfold the current callout from the View menu."""
        i = self.current_fold()
        if i is not None:
            self.toggle(i)

    def task_line(self) -> int | None:
        """Resolve the current task in the active coordinate system."""
        line = self.view.textCursor().blockNumber()
        session = self.adapter.session
        if session.view.rich:
            item = self.headers.get(line)
            return item.first if item and item.checked is not None else None
        if any(
            a.first == line and a.checked is not None
            for a in session.view.revision.parsed.annotations
        ):
            return line
        return None

    def toggle_task(self) -> None:
        """Toggle the task at the caret."""
        line = self.task_line()
        if line is not None:
            self.adapter.command(lambda: self.adapter.session.task(line_number=line))

    def toggle(self, i: int) -> None:
        """Activate the marker in the requested visual block."""
        item = self.headers[i]
        if item.checked is not None:
            self.adapter.command(
                lambda: self.adapter.session.task(line_number=item.first)
            )
        elif item.fold:
            if (
                not self.folded(i)
                and i < self.view.textCursor().blockNumber() < self.ends[i]
            ):
                self.view.setTextCursor(
                    QTextCursor(self.view.document().findBlockByNumber(i))
                )
            self.overrides[i] = not self.folded(i)
            with QSignalBlocker(self.view):
                self.visibility()

    def rect(self, i: int) -> QRect:
        """Return the viewport target shared by painting and hit testing."""
        c = QTextCursor(self.view.document().findBlockByNumber(i))
        r = self.view.cursorRect(c)
        width = 26 if self.headers[i].checked is not None else 42
        return QRect(r.x() - width, r.y(), width, r.height())

    def _panel(self, painter: QPainter, first: int, limit: int) -> None:
        """Extend Qt's text backgrounds through the gutter and paragraph gaps."""
        doc = self.view.document()
        layout = doc.documentLayout()
        edge = round(doc.documentMargin()) - self.view.horizontalScrollBar().value()
        start = self.rect(first).top()
        bottom = start
        content = QRegion()
        header = doc.findBlockByNumber(first)
        for i in range(first, limit):
            block = doc.findBlockByNumber(i)
            if not block.isVisible():
                continue
            c = self.view.cursorRect(QTextCursor(block))
            area = layout.blockBoundingRect(block).toRect()
            area.moveTopLeft(c.topLeft())
            bottom = max(bottom, area.bottom())
            content |= QRegion(area.adjusted(0, 0, 1, 0))
        panel = QRect(
            edge,
            start - 4,
            round(doc.size().width() - 2 * doc.documentMargin()),
            bottom - start + 9,
        )
        painter.save()
        painter.setClipRegion(QRegion(panel) - content)
        painter.setBrush(header.blockFormat().background())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(panel, 5, 5)
        painter.restore()

    def paint(self, painter: QPainter) -> None:
        """Draw visible markers alongside the writing column."""
        for first, end in self.limits.items():
            self._panel(painter, first, end)
        painter.setPen(QColor(self.adapter.highlighter.theme["mode_text"]))
        for i, a in self.headers.items():
            block = self.view.document().findBlockByNumber(i)
            if not block.isVisible():
                continue
            r = self.rect(i)
            if a.checked is not None:
                text = "☑" if a.checked else "☐"
            else:
                text = (("▸ " if self.folded(i) else "▾ ") if a.fold else "") + a.icon
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
            if a.checked is None and not a.title and not block.text():
                painter.drawText(
                    r.right() + 4,
                    r.y(),
                    self.view.viewport().width() - r.right() - 4,
                    r.height(),
                    Qt.AlignmentFlag.AlignVCenter,
                    a.kind.title(),
                )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Handle primary clicks on visible markers only."""
        if (
            isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            for i, a in self.headers.items():
                if (
                    (a.fold or a.checked is not None)
                    and self.view.document().findBlockByNumber(i).isVisible()
                    and self.rect(i).contains(event.position().toPoint())
                ):
                    self.toggle(i)
                    return True
        return False

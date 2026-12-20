"""Project source blocks and inline semantics into a single Qt document."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextList,
    QTextListFormat,
)
from PySide6.QtWidgets import QTextEdit

from src.core.markdown_prose import Run
from src.gui.editor_typography import EditorTypography
from src.gui.widgets.wiki_link_presentation import LinkPresentation


def paint_quotes(view: QTextEdit, painter: QPainter, color: QColor) -> None:
    """Mark visible quotation levels in their indent without changing the text."""
    doc = view.document()
    layout = doc.documentLayout()
    if layout is None:
        return
    block = view.cursorForPosition(QPoint(0, 0)).block()
    top = view.verticalScrollBar().value()
    left = view.horizontalScrollBar().value()
    while block.isValid():
        rect = layout.blockBoundingRect(block).translated(-left, -top)
        if rect.top() > view.viewport().height():
            break
        depth = block.blockFormat().intProperty(QTextFormat.Property.BlockQuoteLevel)
        following = block.next()
        shared = 0
        if depth and following.isValid():
            shared = following.blockFormat().intProperty(
                QTextFormat.Property.BlockQuoteLevel
            )
        for level in range(depth):
            x = doc.documentMargin() + (level + 0.5) * doc.indentWidth() - left
            bottom = rect.bottom()
            if level < shared:
                bottom = layout.blockBoundingRect(following).top() - top
            painter.fillRect(
                round(x), round(rect.top()), 3, round(bottom) - round(rect.top()), color
            )
        block = following


class ProseFormatter:
    """Keep list ownership local to a single render and preserve nested groups."""

    def __init__(
        self, typography: EditorTypography, resolve: Callable[[str], LinkPresentation]
    ) -> None:
        """Use shared typography and the host's target resolver."""
        self.typography = typography
        self.resolve = resolve
        self.lists: dict[int, QTextList] = {}
        self.has_quotes = False
        self.mono = QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont
        ).family()

    def block(
        self, cursor: QTextCursor, run: Run, *, rich: bool = True, source: str = ""
    ) -> None:
        """Format the first run in each paragraph and join its Qt list."""
        info = run.block
        block = QTextBlockFormat()
        block.setHeadingLevel(run.level)
        top, bottom = self.typography.block_margins(run.level)
        if not rich or run.blank:
            top = bottom = 0
        elif run.cell:
            # Cell padding supplies both edges. Paragraph leading adds space
            # below the baseline and makes the text appear top-aligned.
            top = bottom = 0
        elif info.depth and not run.level:
            bottom *= 0.2
        elif info.quote or (
            cursor.blockNumber() and cursor.block().previous().textList()
        ):
            top = max(top, self.typography.block_margins(0)[1])
        if rich and not (info.depth or info.quote or run.cell or run.blank):
            start = source.rfind("\n", 0, run.start) + 1
            prefix = source[start : start + 3]
            block.setLeftMargin(
                (len(prefix) - len(prefix.lstrip(" "))) * self.typography.body_size
            )
        block.setTopMargin(top)
        block.setBottomMargin(bottom)
        if run.cell:
            block.setAlignment(
                {
                    "center": Qt.AlignmentFlag.AlignHCenter,
                    "right": Qt.AlignmentFlag.AlignRight,
                }.get(run.cell.alignment, Qt.AlignmentFlag.AlignLeft)
            )
        block.setLineHeight(
            100 if run.cell else self.typography.line_height_percent,
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
        )
        if info.quote:
            self.has_quotes = True
            block.setProperty(QTextFormat.Property.BlockQuoteLevel, info.quote)
        if info.quote or info.continuation:
            block.setIndent(info.quote + (info.depth if info.continuation else 0))
        cursor.setBlockFormat(block)
        if not info.depth or info.continuation:
            return
        if info.number is None:
            # Qt measures the gap after a disc using the block's space glyph.
            # A fixed-pitch marker keeps it independent of the writing face.
            marker = QTextCharFormat()
            marker.setFontFamilies([self.mono])
            marker.setFontPointSize(self.typography.body_size)
            cursor.setBlockCharFormat(marker)
        if info.group in self.lists:
            self.lists[info.group].add(cursor.block())
            return
        fmt = QTextListFormat()
        fmt.setIndent(info.depth + info.quote)
        if info.number is None:
            fmt.setStyle(QTextListFormat.Style.ListDisc)
        else:
            fmt.setStyle(QTextListFormat.Style.ListDecimal)
            fmt.setStart(info.number)
            fmt.setNumberSuffix(info.marker[-1])
        self.lists[info.group] = cursor.createList(fmt)

    def characters(self, run: Run) -> QTextCharFormat:
        """Keep ordinary destinations distinct from WikiLinks and code literal."""
        fmt = QTextCharFormat()
        fmt.setFontFamilies([self.typography.primary_font_family])
        fmt.setFontPointSize(self.typography.point_size(run.level))
        fmt.setFontItalic(run.italic)
        fmt.setFontStrikeOut(run.strike)
        if run.bold or run.level or (run.cell and run.cell.row == 0):
            fmt.setFontWeight(QFont.Weight.Bold if run.bold else QFont.Weight.DemiBold)
        if run.link:
            fmt.setAnchor(True)
            fmt.setAnchorHref(run.link.target)
            fmt.setToolTip(self.resolve(run.link.target).tooltip)
        elif run.wrapper and run.wrapper.href:
            fmt.setAnchor(True)
            fmt.setAnchorHref(run.wrapper.href)
            fmt.setToolTip(run.wrapper.href)
        elif run.wrapper:
            fmt.setFontFamilies([self.mono])
            fmt.setFontFixedPitch(True)
        return fmt

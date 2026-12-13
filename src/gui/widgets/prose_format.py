"""Project source blocks and inline semantics into a single Qt document."""

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QFont,
    QFontDatabase,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextList,
    QTextListFormat,
)

from src.core.markdown_prose import Run
from src.gui.editor_typography import EditorTypography
from src.gui.widgets.wiki_link_presentation import LinkPresentation


class ProseFormatter:
    """Keep list ownership local to a single render and preserve nested groups."""

    def __init__(
        self, typography: EditorTypography, resolve: Callable[[str], LinkPresentation]
    ) -> None:
        """Use shared typography and the host's target resolver."""
        self.typography = typography
        self.resolve = resolve
        self.lists: dict[int, QTextList] = {}
        self.mono = QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont
        ).family()

    def block(self, cursor: QTextCursor, run: Run) -> None:
        """Format the first run in each paragraph and join its Qt list."""
        info = run.block
        block = QTextBlockFormat()
        block.setHeadingLevel(run.level)
        top, bottom = self.typography.block_margins(run.level)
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
            self.typography.line_height_percent,
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
        )
        if info.quote:
            block.setProperty(QTextFormat.Property.BlockQuoteLevel, info.quote)
        if info.quote or info.continuation:
            block.setIndent(info.quote + (info.depth if info.continuation else 0))
        cursor.setBlockFormat(block)
        if not info.depth or info.continuation:
            return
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

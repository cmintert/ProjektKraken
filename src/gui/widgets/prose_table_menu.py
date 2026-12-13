"""Install source-owned table commands in a host's Insert and Format menus."""

from collections.abc import Callable
from functools import partial

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from src.gui.utils.help_context import declare_inspection
from src.gui.widgets.prose_adapter import ProseAdapter


def install_table_menus(
    adapter: ProseAdapter, insert: QMenu, formatting: QMenu
) -> QMenu:
    """Provide the established writing routes without changing inspector wiring."""
    table = QMenu("Table", insert)
    insert.addMenu(table)
    commands = adapter.session.tables
    actions: list[tuple[QAction, bool]] = []

    def add(menu: QMenu, title: str, operation: Callable[[], None]) -> None:
        action = declare_inspection(
            QAction(title, menu),
            "writing.tables|writing.edit|help-inspect-writing-tables",
        )
        action.triggered.connect(lambda _checked=False: adapter.command(operation))
        menu.addAction(action)
        actions.append((action, title == "Insert table"))

    add(table, "Insert table", commands.insert)
    add(table, "Insert row above", partial(commands.row, after=False))
    add(table, "Insert row below", commands.row)
    add(table, "Delete row", partial(commands.row, delete=True))
    add(table, "Insert column left", partial(commands.column, after=False))
    add(table, "Insert column right", commands.column)
    add(table, "Delete column", partial(commands.column, delete=True))
    add(table, "Delete table", commands.delete)
    for alignment in ("left", "center", "right"):
        add(table, f"Align column {alignment}", partial(commands.align, alignment))
    add(formatting, "Strikethrough", adapter.session.strike)

    def refresh() -> None:
        view = adapter.view
        cursor = view.textCursor()
        inside = cursor.currentTable() is not None
        editable = (
            adapter.session.view.rich
            and view.isEnabled()
            and not view.isReadOnly()
            and not cursor.hasComplexSelection()
        )
        for action, outside in actions:
            enabled = editable and inside != outside
            if action.text() == "Strikethrough":
                enabled = enabled and cursor.hasSelection()
            action.setEnabled(enabled)
            action.setToolTip(
                action.text()
                if enabled
                else "Use editable Rich view. Insert outside a table or select content inside a cell."
            )

    table.aboutToShow.connect(refresh)
    formatting.aboutToShow.connect(refresh)
    refresh()
    return table

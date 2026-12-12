"""Attribute Editor Widget Module.

Provides a table-based interface for editing key-value attribute pairs with support for
different data types.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QHeaderView,
    QInputDialog,
    QMessageBox,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.gui.utils.help_context import declare_inspection
from src.gui.widgets.choice_inputs import ScrollSafeComboBox
from src.gui.widgets.standard_buttons import DestructiveButton


class AttributeEditorWidget(QWidget):
    """A widget for editing a dictionary of attributes (Key-Value pairs).

    Supports String, Number (Float/Int), Boolean, and optional null values.
    """

    attributes_changed = Signal()
    editing_value = Signal(str)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        allow_null: bool = False,
    ) -> None:
        """Initializes the AttributeEditorWidget.

        Args:
            parent (QWidget, optional): The parent widget. Defaults to None.
            allow_null: Whether the type selector permits an explicit null value.

        """
        super().__init__(parent)
        self._allow_null = allow_null
        main_layout = QVBoxLayout(self)
        from src.gui.utils.style_helper import StyleHelper

        StyleHelper.apply_compact_spacing(main_layout)

        # Toolbar
        from src.gui.widgets.overflow_toolbar import OverflowToolBar

        self.action_toolbar = OverflowToolBar()
        from src.gui.widgets.wrapping_buttons import WrappingPushButton

        self.btn_add = declare_inspection(
            WrappingPushButton("Add Attribute"),
            "src-gui-widgets-attribute-editor-attributeeditorwidget-init-self-btn-add|authoring.details|help-inspect-src-gui-widgets-attribute-editor-attributeeditorwidget-init-self-btn-add",
        )
        self.btn_add.clicked.connect(self._on_add)
        self.btn_remove = declare_inspection(
            DestructiveButton("Remove"),
            "src-gui-widgets-attribute-editor-attributeeditorwidget-init-self-btn-remove|authoring.details|help-inspect-src-gui-widgets-attribute-editor-attributeeditorwidget-init-self-btn-remove",
        )
        self.btn_remove.clicked.connect(self._on_remove)
        self.btn_remove.setEnabled(False)

        self.action_toolbar.add_button(self.btn_add, priority=10, pinned=True)
        self.action_toolbar.add_button(self.btn_remove)
        main_layout.addWidget(self.action_toolbar)

        # Table
        self.table = declare_inspection(
            QTableWidget(),
            "src-gui-widgets-attribute-editor-attributeeditorwidget-init-self-table|authoring.details|help-inspect-src-gui-widgets-attribute-editor-attributeeditorwidget-init-self-table",
        )
        self.table.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )
        self.table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Name", "Value", "Type", "Source"])
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.setColumnHidden(3, True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._update_button_states)

        # Set up custom delegate for type-aware editing
        from src.gui.delegates.attribute_delegate import AttributeDelegate

        self._delegate = AttributeDelegate(self.table)
        self._delegate.set_attribute_widget(self)
        self.table.setItemDelegate(self._delegate)

        main_layout.addWidget(self.table)

        self._block_signals = False
        self._hidden_attributes: Dict[str, Any] = {}

    def load_attributes(
        self,
        attributes: Dict[str, Any],
        *,
        show_hidden: bool = False,
    ) -> None:
        """Populate the table, hiding underscore-prefixed keys by default.

        Hidden values remain preserved by :meth:`get_attributes` even though
        their rows are not displayed.
        """
        self._hidden_attributes = (
            {}
            if show_hidden
            else {
                key: value for key, value in attributes.items() if key.startswith("_")
            }
        )
        display_attributes = (
            attributes
            if show_hidden
            else {
                key: value
                for key, value in attributes.items()
                if not key.startswith("_")
            }
        )

        with self._bulk_table_update():
            self.table.setRowCount(0)
            self.table.setColumnHidden(3, True)
            self.table.setRowCount(len(display_attributes))
            for row, (key, value) in enumerate(display_attributes.items()):
                self._populate_row(row, key, value)

    @contextmanager
    def _bulk_table_update(self) -> Iterator[None]:
        """Avoid recalculating content-based sizes as individual cells change."""
        table = self.table
        vertical = table.verticalHeader()
        horizontal = table.horizontalHeader()
        columns = (2, 3)
        column_modes = [horizontal.sectionResizeMode(col) for col in columns]
        previous = self._block_signals
        updates = table.updatesEnabled()
        self._block_signals = True
        table.setUpdatesEnabled(False)
        fixed = QHeaderView.ResizeMode.Fixed
        vertical.setSectionResizeMode(fixed)
        for column in columns:
            horizontal.setSectionResizeMode(column, fixed)
        try:
            yield
        finally:
            vertical.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            for column, mode in zip(columns, column_modes, strict=True):
                horizontal.setSectionResizeMode(column, mode)
            table.setUpdatesEnabled(updates)
            self._block_signals = previous

    def refresh_attributes(self, attributes: dict[str, Any]) -> None:
        """Refresh resolved values in place when the table structure is unchanged."""
        visible = [
            (key, value) for key, value in attributes.items() if not key.startswith("_")
        ]
        if [key for key, _ in visible] != self._row_keys():
            self.load_attributes(attributes)
            return
        self._hidden_attributes = {
            key: value for key, value in attributes.items() if key.startswith("_")
        }
        with self._bulk_table_update():
            for row, (_, value) in enumerate(visible):
                self._set_row_value(row, value)

    def _row_keys(self) -> list[str]:
        keys: list[str] = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            keys.append(item.text() if item is not None else "")
        return keys

    def _set_row_value(self, row: int, value: Any) -> None:
        value_type, text = self._display_value(value)
        item = self.table.item(row, 1)
        combo = self.table.cellWidget(row, 2)
        if item is not None and item.text() != text:
            item.setText(text)
        if isinstance(combo, QComboBox) and combo.currentText() != value_type:
            combo.setCurrentText(value_type)

    def _display_value(self, value: Any) -> tuple[str, str]:
        if value is None and self._allow_null:
            return "Null", ""
        if isinstance(value, bool):
            return "Boolean", str(value)
        if isinstance(value, (int, float)):
            return "Number", str(value)
        return "String", str(value) if value is not None else ""

    def get_attributes(self) -> Dict[str, Any]:
        """Returns a dictionary representing the current table state."""
        attrs = dict(self._hidden_attributes)
        for row in range(self.table.rowCount()):
            key_item = self.table.item(row, 0)
            val_item = self.table.item(row, 1)
            type_widget = self.table.cellWidget(row, 2)

            if not key_item or not val_item or not isinstance(type_widget, QComboBox):
                continue

            key = key_item.text().strip()
            if not key:
                continue

            raw_val = val_item.text()
            val_type = type_widget.currentText()

            parsed_val = self._parse_value(raw_val, val_type)
            attrs[key] = parsed_val

        return attrs

    def set_source_labels(
        self, sources: dict[str, dict[str, Any]], dates: dict[str, str] | None = None
    ) -> None:
        """Show the effective owner of each visible attribute as a row tooltip."""
        with self._bulk_table_update():
            self.table.setColumnHidden(3, False)
            for row in range(self.table.rowCount()):
                name_item = self.table.item(row, 0)
                value_item = self.table.item(row, 1)
                if name_item is None or value_item is None:
                    continue
                source = sources.get(name_item.text().strip(), {})
                label = (
                    "Entity baseline"
                    if source.get("kind") != "relation"
                    else f"{source.get('event_name') or 'Event'} "
                    f"(event payload at {source.get('event_date')})"
                )
                text = (
                    str(source.get("event_name") or "Event")
                    if source.get("kind") == "relation"
                    else "Base"
                )
                if dates and (key_date := dates.get(name_item.text().strip())):
                    label = f"{text} · {key_date}"
                    text = key_date
                current = self.table.item(row, 3)
                if (
                    current is not None
                    and current.text() == text
                    and current.toolTip() == label
                ):
                    continue
                name_item.setToolTip(label)
                if value_item is not None:
                    value_item.setToolTip(label)
                source_item = QTableWidgetItem(text)
                source_item.setToolTip(label)
                source_item.setFlags(source_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 3, source_item)

    def update_attribute_value(self, key: str, value: Any) -> None:
        """Updates the value of an existing attribute in the table without breaking focus.

        Args:
            key (str): The attribute key.
            value (Any): The new value.
        """
        previous = self._block_signals
        self._block_signals = True
        try:
            for row, name in enumerate(self._row_keys()):
                if name.strip() == key:
                    self._set_row_value(row, value)
                    break
        finally:
            self._block_signals = previous

    def _add_row(self, key: str = "", value: Optional[Any] = None) -> None:
        """Adds a new row to the attribute table.

        Args:
            key (str, optional): The attribute key. Defaults to "".
            value (Any, optional): The attribute value. Defaults to None.

        """
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._populate_row(row, key, value)

    def _populate_row(self, row: int, key: str, value: Any) -> None:
        val_type, str_val = self._display_value(value)

        # Key
        self.table.setItem(row, 0, QTableWidgetItem(key))

        # Value
        self.table.setItem(row, 1, QTableWidgetItem(str_val))

        # Type ComboBox
        combo = declare_inspection(
            ScrollSafeComboBox(),
            "src-gui-widgets-attribute-editor-attributeeditorwidget-add-row-combo|authoring.details|help-inspect-src-gui-widgets-attribute-editor-attributeeditorwidget-add-row-combo",
        )
        combo.addItems(["String", "Number", "Boolean"])
        if self._allow_null:
            combo.addItem("Null")
        combo.setCurrentText(val_type)
        combo.currentTextChanged.connect(lambda: self._on_type_changed(row))
        self.table.setCellWidget(row, 2, combo)

    def update_suggestions(self, keys: List[str]) -> None:
        """Updates the attribute key suggestions.

        Args:
            keys: List of existing attribute keys.

        """
        self._suggestion_keys = keys

    @Slot()
    def _on_add(self) -> None:
        """Handles adding a new attribute.

        Prompts for the attribute key and adds a new row.
        """
        suggestions = getattr(self, "_suggestion_keys", [])
        key, ok = QInputDialog.getItem(
            self, "New Attribute", "Attribute Name:", suggestions, 0, True
        )
        if ok and key:
            key = key.strip()
            # Check for duplicates
            existing_keys = self.get_attributes().keys()
            if key in existing_keys:
                QMessageBox.warning(
                    self,
                    "Duplicate Attribute",
                    f"The attribute name '{key}' already exists.\n\n"
                    "Each attribute must have a unique name.\n\n"
                    "To fix:\n"
                    "1. Choose a different name\n"
                    "2. Or modify the existing attribute with this name\n"
                    "3. Consider using a naming pattern like 'name_2', 'name_v2'",
                )
                return

            self._block_signals = True
            self._add_row(key, "")
            self._block_signals = False
            self.attributes_changed.emit()

    @Slot()
    def _on_remove(self) -> None:
        """Handles removing the selected attribute."""
        current_row = self.table.currentRow()
        if current_row >= 0:
            self.table.removeRow(current_row)
            self.attributes_changed.emit()

    def _update_button_states(self) -> None:
        """Updates enabled state for Remove button based on selection."""
        has_selection = self.table.currentRow() >= 0
        self.btn_remove.setEnabled(has_selection)

    @Slot(QTableWidgetItem)
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        """Handles table item changes.

        Args:
            item (QTableWidgetItem): The changed item.

        """
        if not self._block_signals:
            self.attributes_changed.emit()

    @Slot(int)
    def _on_type_changed(self, row: int) -> None:
        """Handles attribute type changes.

        Args:
            row (int): The row number of the changed type.

        """
        if not self._block_signals:
            self.attributes_changed.emit()

    def _parse_value(self, raw_val: str, val_type: str) -> Any:
        """Parses a raw string value to the specified type.

        Args:
            raw_val (str): The raw value as a string.
            val_type: The selected value type.

        Returns:
            Any: The parsed value in the appropriate type.

        """
        if val_type == "Null" and self._allow_null:
            return None

        if val_type == "Number":
            try:
                if "." in raw_val:
                    return float(raw_val)
                return int(raw_val)
            except ValueError:
                return 0  # Fallback

        if val_type == "Boolean":
            return raw_val.lower() in {"true", "1", "yes", "on"}

        return raw_val

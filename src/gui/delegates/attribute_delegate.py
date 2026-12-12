"""Attribute Delegate Module.

Provides type-aware editing widgets for the attribute editor table.
"""

import logging
from typing import Any, Optional, cast

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.numeric_inputs import ScrollSafeDoubleSpinBox

logger = logging.getLogger(__name__)


class AttributeDelegate(QStyledItemDelegate):
    """A delegate for rendering and editing attribute values based on their type.

    Provides native widgets for different data types:
    - Boolean: Checkbox
    - Number: SpinBox
    - String: Line edit (default)
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Initialize the attribute delegate.

        Args:
            parent: Parent widget.
        """
        super().__init__(parent)
        self._attribute_widget: Any = None

    def set_attribute_widget(self, widget: QWidget) -> None:
        """Set reference to the AttributeEditorWidget for accessing type info.

        Args:
            widget: The AttributeEditorWidget instance.
        """
        self._attribute_widget = widget

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Distinguish the focused editable cell before an editor is opened."""
        super().paint(painter, option, index)
        # PySide6 stubs omit these inherited QStyleOption fields.
        state = option.state  # type: ignore[attr-defined]
        if (
            state & QStyle.StateFlag.State_HasFocus
            and state & QStyle.StateFlag.State_Enabled
            and index.flags() & Qt.ItemFlag.ItemIsEditable
        ):
            StyleHelper.draw_item_focus_frame(
                painter,
                option.rect,  # type: ignore[attr-defined]
            )

    def createEditor(
        self,
        parent: QWidget,
        option: QStyleOptionViewItem,
        index: Any,
    ) -> QWidget:
        """Create the appropriate editor widget based on attribute type.

        Args:
            parent: Parent widget for the editor.
            option: Style options.
            index: Model index being edited.

        Returns:
            Editor widget or None to use default.
        """
        # Only customize column 1 (Value column)
        if index.column() != 1:
            return super().createEditor(parent, option, index)

        if not self._attribute_widget:
            return super().createEditor(parent, option, index)

        # Get the type from column 2 (Type column)
        table = self._attribute_widget.table
        row = index.row()
        type_widget = table.cellWidget(row, 2)

        if not type_widget:
            return super().createEditor(parent, option, index)

        value_type = type_widget.currentText()
        key = table.item(row, 0).text().strip()

        def started() -> None:
            self._attribute_widget.editing_value.emit(key)

        # Create appropriate editor based on type
        if value_type == "Boolean":
            # Use checkbox for boolean values
            checkbox = declare_inspection(
                QCheckBox(parent),
                "src-gui-delegates-attribute-delegate-attributedelegate-createeditor-checkbox|authoring.details|help-inspect-src-gui-delegates-attribute-delegate-attributedelegate-createeditor-checkbox",
            )
            checkbox.clicked.connect(started)
            return checkbox

        elif value_type == "Number":
            # Use double spinbox for numbers
            spinbox = declare_inspection(
                ScrollSafeDoubleSpinBox(parent),
                "src-gui-delegates-attribute-delegate-attributedelegate-createeditor-spinbox|authoring.details|help-inspect-src-gui-delegates-attribute-delegate-attributedelegate-createeditor-spinbox",
            )
            spinbox.setRange(-999999999.0, 999999999.0)
            spinbox.setDecimals(6)
            spinbox.lineEdit().textEdited.connect(started)
            return spinbox

        editor = super().createEditor(parent, option, index)
        if hasattr(editor, "textEdited"):
            editor.textEdited.connect(started)
        return editor

    def setEditorData(self, editor: QWidget, index: Any) -> None:
        """Set the editor's initial value from the model.

        Args:
            editor: The editor widget.
            index: Model index.
        """
        value = index.model().data(index, Qt.ItemDataRole.EditRole)

        if isinstance(editor, QCheckBox):
            # Parse boolean value
            is_checked = str(value).lower() in {"true", "1", "yes", "on"}
            editor.setChecked(is_checked)

        elif isinstance(editor, ScrollSafeDoubleSpinBox):
            # Parse numeric value
            try:
                numeric_value = float(value) if value else 0.0
                editor.setValue(numeric_value)
            except (ValueError, TypeError):
                editor.setValue(0.0)

        else:
            # Default string handling
            super().setEditorData(editor, index)

    def setModelData(
        self,
        editor: QWidget,
        model: Any,
        index: Any,
    ) -> None:
        """Update the model with the editor's value.

        Args:
            editor: The editor widget.
            model: The data model.
            index: Model index.
        """
        if isinstance(editor, QCheckBox):
            # Store boolean as string
            value = "True" if editor.isChecked() else "False"
            model.setData(index, value, Qt.ItemDataRole.EditRole)

        elif isinstance(editor, ScrollSafeDoubleSpinBox):
            # Store number as string
            value = str(editor.value())
            model.setData(index, value, Qt.ItemDataRole.EditRole)

        else:
            # Default string handling
            super().setModelData(editor, model, index)

    def updateEditorGeometry(
        self,
        editor: QWidget,
        option: QStyleOptionViewItem,
        index: Any,
    ) -> None:
        """Update the editor widget's geometry.

        Args:
            editor: The editor widget.
            option: Style options.
            index: Model index.
        """
        editor.setGeometry(cast(Any, option).rect)

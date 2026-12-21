"""Event List Widget Module.

Displays a list of events with controls for refreshing and deleting.
"""

from typing import List, Optional

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.core.events import Event
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.action_flow_layout import ActionFlowLayout
from src.gui.widgets.empty_state_widget import EmptyStateWidget
from src.gui.widgets.standard_buttons import StandardButton as QPushButton


class EventListWidget(QWidget):
    """A dumb widget that purely displays a list of events.

    Emits signals when user interacts. Does NOT query the database itself.
    """

    # Signals for user actions
    event_selected = Signal(str)  # event_id
    refresh_requested = Signal()
    delete_requested = Signal(str)  # event_id
    create_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Initializes the EventListWidget.

        Args:
            parent: The parent widget, if any.

        """
        super().__init__(parent)
        if parent:
            self.setParent(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        main_layout = QVBoxLayout(self)
        StyleHelper.apply_standard_list_spacing(main_layout)

        # Controls
        self.btn_refresh = declare_inspection(
            QPushButton("Refresh List"),
            "src-gui-widgets-event-list-eventlistwidget-init-self-btn-refresh|explorer.browsing|help-inspect-src-gui-widgets-event-list-eventlistwidget-init-self-btn-refresh",
        )
        self.btn_refresh.clicked.connect(self.refresh_requested.emit)

        self.btn_delete = declare_inspection(
            QPushButton("Delete Selected"),
            "src-gui-widgets-event-list-eventlistwidget-init-self-btn-delete|authoring.delete|help-inspect-src-gui-widgets-event-list-eventlistwidget-init-self-btn-delete",
        )
        self.btn_delete.clicked.connect(self._on_delete_clicked)
        self.btn_delete.setEnabled(False)

        top_bar = ActionFlowLayout()
        top_bar.addWidget(self.btn_refresh)
        top_bar.addWidget(self.btn_delete)
        main_layout.addLayout(top_bar)

        # List View
        self.list_widget = declare_inspection(
            QListWidget(),
            "src-gui-widgets-event-list-eventlistwidget-init-self-list-widget|explorer.browsing|help-inspect-src-gui-widgets-event-list-eventlistwidget-init-self-list-widget",
        )
        self.list_widget.itemSelectionChanged.connect(self._on_selection_changed)
        main_layout.addWidget(self.list_widget, 1)

        # Empty State
        self.empty_state = EmptyStateWidget(
            title="No Events Found",
            description="Events mark the key moments in your world's history.",
            parent=self,
        )
        declare_inspection(
            self.empty_state.add_action(
                "Create First Event", self.create_requested.emit, primary=True
            ),
            "empty.EventListWidget.__init__.74|authoring.create|help-inspect-empty-eventlistwidget-init-74",
        )
        main_layout.addWidget(self.empty_state, 1)

    def set_events(self, events: List[Event]) -> None:
        """Populates the list widget with the provided events.

        Args:
            events (List[Event]): A list of Event objects to display.

        """
        self.list_widget.clear()

        if not events:
            self.list_widget.hide()
            self.empty_state.show()
            return

        self.list_widget.show()
        self.empty_state.hide()

        for event in events:
            label = f"{event.name} [{event.lore_date}] ({event.type})"
            item = QListWidgetItem(label)
            item.setData(100, event.id)  # Store ID in custom role
            self.list_widget.addItem(item)

    @Slot()
    def _on_selection_changed(self) -> None:
        """Handles event selection changes.

        Emits the event_selected signal and enables/disables the delete button.
        """
        items = self.list_widget.selectedItems()
        if items:
            event_id = items[0].data(100)
            self.event_selected.emit(event_id)
            self.btn_delete.setEnabled(True)
        else:
            self.btn_delete.setEnabled(False)

    @Slot()
    def _on_delete_clicked(self) -> None:
        """Handles delete button clicks.

        Emits the delete_requested signal with the selected event ID.
        """
        items = self.list_widget.selectedItems()
        if items:
            event_id = items[0].data(100)
            self.delete_requested.emit(event_id)

    def minimumSizeHint(self) -> QSize:
        """Override to prevent dock collapse.

        Returns:
            QSize: Minimum size for usable event list.

        """
        from PySide6.QtCore import QSize

        return QSize(250, 200)

    def sizeHint(self) -> QSize:
        """Preferred size for the event list.

        Returns:
            QSize: Comfortable working size.

        """
        from PySide6.QtCore import QSize

        return QSize(350, 500)

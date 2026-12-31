"""Unified List Widget Module.

Provides a unified list view displaying both events and entities with filtering and
color-coded differentiation.
"""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from PySide6.QtCore import (
    QMimeData,
    QModelIndex,
    QPersistentModelIndex,
    QSignalBlocker,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QDrag, QMouseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QLayout,
    QLineEdit,
    QListView,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.authoring_scope import AuthoringScope
from src.core.calendar import CalendarConverter
from src.core.command import LoreMutationEffect
from src.core.entities import Entity
from src.core.events import Event
from src.gui.models.explorer_filter_proxy import ExplorerFilterProxyModel
from src.gui.models.explorer_model import ExplorerItem, ExplorerModel
from src.gui.ui_constants import COMPLETION_FEEDBACK_TIMEOUT_MS
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.auto_closing_message_box import AutoClosingMessageBox
from src.gui.widgets.empty_state_widget import EmptyStateWidget
from src.gui.widgets.menu_caret import PhosphorPushMenuButton
from src.gui.widgets.overflow_toolbar import OverflowToolBar
from src.gui.widgets.standard_buttons import DestructiveButton
from src.gui.widgets.standard_buttons import StandardButton as QPushButton

KRAKEN_ITEM_MIME_TYPE = "application/x-kraken-item"
logger = logging.getLogger(__name__)


class DraggableListView(QListView):
    """A QListView that supports dragging items with custom MIME data.

    Drag data format (JSON): {"id": "uuid", "type": "event|entity", "name": "Display
    Name"}
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Initialize with drag enabled."""
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QListView.DragDropMode.DragOnly)
        self._drag_pill = None  # Will be created during drag
        self._pressed_row = QPersistentModelIndex()
        self._pointer_pressed = False
        self.setMouseTracking(True)  # Enable mouse tracking for hover effects

    drag_started = Signal()
    pointer_selection_finished = Signal(bool)

    @property
    def pointer_selection_pending(self) -> bool:
        """Whether the current selection was made during a plain row press."""
        return self._pointer_pressed

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Override to deselect items when clicking into free space.

        Args:
            event: The mouse event.

        """
        index = self.indexAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and not event.modifiers():
            self._pressed_row = QPersistentModelIndex(index)
            self._pointer_pressed = index.isValid()
        if not index.isValid():
            self.clearSelection()
            self.setCurrentIndex(QModelIndex())

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Commit selection only after a non-drag release on the pressed row."""
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton or not self._pointer_pressed:
            return
        pressed = self._pressed_row
        self._reset_pointer_selection()
        self.pointer_selection_finished.emit(
            pressed.isValid()
            and pressed
            == QPersistentModelIndex(self.indexAt(event.position().toPoint()))
        )

    def _reset_pointer_selection(self) -> None:
        self._pressed_row = QPersistentModelIndex()
        self._pointer_pressed = False

    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        """Override to provide custom MIME data for dragged items.

        Also shows a drag pill widget that follows the cursor.

        Args:
            supportedActions: The drag actions supported.

        """
        index = self.currentIndex()
        if not index.isValid():
            return

        self._reset_pointer_selection()
        self.drag_started.emit()

        # Get data from model using custom roles
        model = self.model()
        if not model:
            return

        # Need to map to source model if using proxy
        source_index = index
        if isinstance(model, QSortFilterProxyModel):
            source_index = model.mapToSource(index)
            source_model = model.sourceModel()
        else:
            source_model = model
        if source_model is None:
            return

        # Extract item data using custom roles
        item_id = source_model.data(source_index, ExplorerModel.ItemIdRole)
        item_type = source_model.data(source_index, ExplorerModel.ItemTypeRole)
        item_name = source_model.data(source_index, ExplorerModel.ItemNameRole)

        if not item_id or not item_type:
            return

        # Build MIME data
        data = {"id": item_id, "type": item_type, "name": item_name}

        mime_data = QMimeData()
        mime_data.setData(KRAKEN_ITEM_MIME_TYPE, json.dumps(data).encode("utf-8"))

        # Also set plain text for debugging/compatibility
        mime_data.setText(f"{item_type}:{item_id}")

        # Create drag pill widget to follow cursor
        from src.gui.widgets.drag_pill import DragPill

        # Create the pill but don't show it as a window
        pill = DragPill(item_name=item_name, item_type=item_type)
        # Force layout update to get correct size
        pill.adjustSize()

        # Render to pixmap
        pixmap = pill.grab()

        # Create and execute drag
        drag = QDrag(self)
        drag.setMimeData(mime_data)
        drag.setPixmap(pixmap)

        # Set hotspot to the pill's defined offset (default 10, 10)
        # This aligns the cursor with the defined hotspot on the pill
        drag.setHotSpot(pill.cursor_offset)

        drag.exec(Qt.DropAction.CopyAction)

        # Clean up
        pill.deleteLater()

    def _on_drag_finished(self) -> None:
        """Clean up drag pill when drag finishes."""
        if self._drag_pill:
            self._drag_pill.hide()
            self._drag_pill.deleteLater()
            self._drag_pill = None


class UnifiedListWidget(QWidget):
    """A unified list widget determining displaying both Events and Entities.

    Differentiates items by color.
    """

    # Signals
    item_selected = Signal(str, str)  # type ("event"|"entity"), id
    items_selected = Signal(list)  # list of (type, id) tuples for multi-selection
    refresh_requested = Signal()
    batch_edit_requested = Signal()
    delete_requested = Signal(str, str)  # type, id
    create_event_requested = Signal()
    create_entity_requested = Signal()
    create_map_requested = Signal()
    sample_world_requested = Signal()
    show_filter_dialog_requested = Signal()  # Request to open filter dialog
    clear_filter_requested = Signal()  # Request to clear filters
    status_message_requested = Signal(str, int)  # message, timeout_ms (Toast-like)
    drag_started = Signal()
    export_obsidian_requested = Signal(str, str)  # type, id
    context_tags_edit_requested = Signal()
    context_tags_enable_requested = Signal()
    context_tags_disable_requested = Signal()
    context_tags_review_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Initializes the UnifiedListWidget.

        Args:
            parent (QWidget, optional): The parent widget. Defaults to None.

        """
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        # Set size policy to prevent dock collapse
        from PySide6.QtWidgets import QSizePolicy

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        main_layout = QVBoxLayout(self)
        main_layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        StyleHelper.apply_standard_list_spacing(main_layout)
        StyleHelper.apply_panel_spacing(main_layout)

        # Toolbar
        self.action_toolbar = OverflowToolBar(self)

        # New Button with Menu
        # New Button with Menu
        from src.gui.utils.shortcut_manager import ShortcutManager

        self.btn_new = declare_inspection(
            PhosphorPushMenuButton("New..."),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-new|authoring.create|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-new",
        )
        self.new_menu = declare_inspection(
            QMenu(self),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-new-menu|authoring.create|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-new-menu",
        )

        # Create Event Action
        self.action_create_event = declare_inspection(
            self.new_menu.addAction("Create Event"),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-action-create-event|authoring.create|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-action-create-event",
        )
        self.action_create_event.setShortcut(ShortcutManager.CREATE_EVENT.key_sequence)
        self.action_create_event.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.action_create_event.triggered.connect(self._create_event_trigger)
        self.addAction(
            self.action_create_event
        )  # IMPORTANT: Add to widget so it works in window

        # Create Entity Action
        self.action_create_entity = declare_inspection(
            self.new_menu.addAction("Create Entity"),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-action-create-entity|authoring.create|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-action-create-entity",
        )
        self.action_create_entity.setShortcut(
            ShortcutManager.CREATE_ENTITY.key_sequence
        )
        self.action_create_entity.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.action_create_entity.triggered.connect(self._create_entity_trigger)
        self.addAction(self.action_create_entity)

        # Create Map Action
        self.action_create_map = declare_inspection(
            self.new_menu.addAction("Create Map"),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-action-create-map|authoring.create|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-action-create-map",
        )
        self.action_create_map.setShortcut(ShortcutManager.CREATE_MAP.key_sequence)
        self.action_create_map.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.action_create_map.triggered.connect(self._create_map_trigger)
        self.addAction(self.action_create_map)

        self.btn_new.setMenu(self.new_menu)

        # Set Tooltip
        tooltip_text = (
            f"Create New Item\n"
            f"• {ShortcutManager.CREATE_EVENT.tooltip}\n"
            f"• {ShortcutManager.CREATE_ENTITY.tooltip}\n"
            f"• {ShortcutManager.CREATE_MAP.tooltip}"
        )
        self.btn_new.setToolTip(tooltip_text)

        self.action_toolbar.add_button(
            self.btn_new,
            priority=100,
            pinned=True,
        )

        self.btn_refresh = declare_inspection(
            QPushButton("Refresh"),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-refresh|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-refresh",
        )
        self.btn_refresh.setToolTip("Reload the list from the project database")
        self.btn_refresh.clicked.connect(self.refresh_requested.emit)
        self.action_toolbar.add_button(self.btn_refresh, priority=60)

        self.btn_batch_edit = declare_inspection(
            QPushButton("Batch Edit…"),
            "explorer-batch-edit|explorer.batch-edit|help-explorer-batch-edit",
        )
        self.btn_batch_edit.setToolTip("Check objects to edit their tags or attributes")
        self.btn_batch_edit.setEnabled(False)
        self.btn_batch_edit.clicked.connect(self.batch_edit_requested.emit)
        self.action_toolbar.add_button(self.btn_batch_edit, priority=70)

        self.btn_delete = declare_inspection(
            DestructiveButton("Delete"),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-delete|authoring.delete|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-delete",
        )
        self.btn_delete.setToolTip("Permanently delete the selected item(s)")
        self.btn_delete.clicked.connect(self._on_delete_clicked)
        self.btn_delete.setEnabled(False)
        self.action_toolbar.add_button(self.btn_delete, priority=80)

        main_layout.addWidget(self.action_toolbar)

        from src.gui.widgets.context_tag_bar import ContextTagBar

        self.context_tag_bar = ContextTagBar()
        self.context_tag_bar.edit_requested.connect(
            self.context_tags_edit_requested.emit
        )
        self.context_tag_bar.enable_requested.connect(
            self.context_tags_enable_requested.emit
        )
        self.context_tag_bar.disable_requested.connect(
            self.context_tags_disable_requested.emit
        )
        self.context_tag_bar.review_requested.connect(
            self.context_tags_review_requested.emit
        )
        main_layout.addWidget(self.context_tag_bar)

        # Search Bar (Live filtering)
        self.search_bar = declare_inspection(
            QLineEdit(),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-search-bar|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-search-bar",
        )
        self.search_bar.setPlaceholderText("Search...")
        self.search_bar.setToolTip(
            "Type here to instantly filter items by name or type"
        )
        self.search_bar.setClearButtonEnabled(True)
        self.search_bar.textChanged.connect(self._on_search_text_changed)
        main_layout.addWidget(self.search_bar)

        # Filter Row (Dynamic Types and Tags)
        from src.gui.widgets.action_flow_layout import ActionFlowLayout

        filters = QWidget()
        filter_row = ActionFlowLayout(filters, uniform_height=True)
        filter_row.setContentsMargins(0, 0, 0, 0)

        # Category filter (Events/Entities)
        self.filter_combo = declare_inspection(
            QComboBox(),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-filter-combo|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-filter-combo",
        )
        self.filter_combo.addItems(["All Items", "Events Only", "Entities Only"])
        self.filter_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.filter_combo.setMinimumContentsLength(7)
        self.filter_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.filter_combo.setToolTip("Filter the list by primary category type")
        self.filter_combo.currentTextChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self.filter_combo, stretch=1)

        # Advanced Filter Button
        self.btn_filter = declare_inspection(
            QPushButton("Filter..."),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-filter|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-filter",
        )
        self.btn_filter.setToolTip("Open advanced filtering options (tags, subtypes)")
        self.btn_filter.clicked.connect(self.show_filter_dialog_requested.emit)

        # Clear Filters button - keeps concept but might need to signal to clear backend
        # filter. For now, we'll keep it to clear the backend filter via signal
        # Clear Filters button - keeps concept but might need to signal to clear backend
        # filter. For no
        self.btn_clear_filters = declare_inspection(
            QPushButton("Clear Filters"),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-clear-filters|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-clear-filters",
        )
        self.btn_clear_filters.setToolTip("Reset all search terms and active filters")
        self.btn_clear_filters.clicked.connect(self._request_clear_filters)

        # Sort dropdown
        self.sort_combo = declare_inspection(
            QComboBox(),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-sort-combo|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-sort-combo",
        )
        self.sort_combo.addItems(["Name", "Created", "Lore Date", "Type"])
        self.sort_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.sort_combo.setMinimumContentsLength(5)
        self.sort_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.sort_combo.setToolTip("Sort list items by the selected property")
        self.sort_combo.currentTextChanged.connect(self._on_sort_changed)
        filter_row.addWidget(self.sort_combo, stretch=1)

        # Sort direction toggle
        from src.core.theme_manager import ThemeManager
        from src.gui.utils.icon_loader import load_icon

        self.btn_sort_dir = declare_inspection(
            QToolButton(),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-sort-dir|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-sort-dir",
        )
        self.btn_sort_dir.setAccessibleName("Change sort direction")
        self.btn_sort_dir.setToolTip("Switch between Ascending and Descending order")
        theme = ThemeManager().get_theme()
        text_dim = theme["text_dim"]
        self.btn_sort_dir.setIcon(
            load_icon("default_assets/icons/ui_icons/arrow_up.svg", color=text_dim)
        )
        self.btn_sort_dir.setStyleSheet(StyleHelper.get_flat_tool_button_style())
        self.btn_sort_dir.clicked.connect(self._toggle_sort_direction)

        # Hashed Colors toggle
        self.btn_hashed_colors = declare_inspection(
            QToolButton(),
            "src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-hashed-colors|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-init-self-btn-hashed-colors",
        )
        self.btn_hashed_colors.setAccessibleName("Color items by type")
        self.btn_hashed_colors.setToolTip(
            "Color-code items by their unique Type category"
        )
        self.btn_hashed_colors.setCheckable(True)
        self.btn_hashed_colors.setStyleSheet(StyleHelper.get_flat_tool_button_style())
        self.btn_hashed_colors.setIcon(
            load_icon("default_assets/icons/ui_icons/palette.svg", color=text_dim)
        )
        self.btn_hashed_colors.clicked.connect(self._on_hashed_colors_toggled)

        self.filter_action_toolbar = OverflowToolBar(self)
        self.filter_action_toolbar.add_button(self.btn_filter, priority=100)
        self.filter_action_toolbar.add_button(self.btn_sort_dir, priority=80)
        self.filter_action_toolbar.add_button(self.btn_hashed_colors, priority=60)
        self.filter_action_toolbar.add_button(self.btn_clear_filters, priority=20)
        filter_row.addWidget(self.filter_action_toolbar)

        main_layout.addWidget(filters)

        # Create model and proxy for virtualization
        self._model = ExplorerModel(self)
        self._proxy_model = ExplorerFilterProxyModel(self)
        self._proxy_model.setSourceModel(self._model)
        self._proxy_model.setSortRole(ExplorerFilterProxyModel.SourceOrderRole)
        self._proxy_model.sort(0, Qt.SortOrder.AscendingOrder)
        self._active_item: tuple[str, str] | None = None
        self._delete_feedback: AutoClosingMessageBox | None = None

        # List (with drag support and virtualization)
        self.list_widget = DraggableListView()
        self.list_widget.setModel(self._proxy_model)
        from src.gui.delegates.explorer_delegate import ExplorerDelegate

        self.list_widget.setItemDelegate(ExplorerDelegate(self.list_widget))
        self.list_widget.setStyleSheet(StyleHelper.get_checkbox_style())
        # Use SingleSelection to prevent box-select interfering with drag operations
        self.list_widget.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.list_widget.selectionModel().selectionChanged.connect(
            self._on_selection_changed
        )
        self.list_widget.drag_started.connect(self.drag_started)

        # Enable context menu on the list
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)

        main_layout.addWidget(self.list_widget)

        # Empty State
        self.empty_state = EmptyStateWidget(
            title="No Items Found",
            description=(
                "Your world is empty. Create events, entities, or maps to"
                " start building."
            ),
            parent=self,
        )
        declare_inspection(
            self.empty_state.add_action(
                "Create Event", self.create_event_requested.emit, primary=True
            ),
            "empty.UnifiedListWidget.__init__.409|authoring.create|help-inspect-empty-unifiedlistwidget-init-409",
        )
        declare_inspection(
            self.empty_state.add_action(
                "Create Entity", self.create_entity_requested.emit, primary=True
            ),
            "empty.UnifiedListWidget.__init__.412|authoring.create|help-inspect-empty-unifiedlistwidget-init-412",
        )
        self.btn_sample_world = declare_inspection(
            self.empty_state.add_action(
                "Open sample world", self.sample_world_requested.emit
            ),
            "empty.UnifiedListWidget.sample-world|world.sample|help-inspect-empty-unifiedlistwidget-sample-world",
        )
        self._sample_world_offered = False
        self.btn_sample_world.hide()
        main_layout.addWidget(self.empty_state)
        from src.gui.widgets.responsive_form import scroll_section_contents

        self.controls_scroll = scroll_section_contents(self)

        # Data Cache
        self._events: List[Event] = []
        self._entities: List[Entity] = []
        self._search_term = ""  # Track current search term
        self._advanced_filter_config: dict = {}  # Advanced filter settings (tags)
        self._sort_ascending = True  # Sort direction
        self._calendar_converter: Optional[CalendarConverter] = None

        # Filter State
        # self._active_types: set = set()  # Removed: Backend handled
        # self._active_tags: set = set()   # Removed: Backend handled

        # Theme connection for checkbox style updates
        from src.core.theme_manager import ThemeManager

        connect_theme(self, self._on_theme_changed)

        self._model.dataChanged.connect(self._update_delete_button_state)
        self._render_list()

    @Slot(dict)
    def _on_theme_changed(self, theme: dict) -> None:
        """Handle theme change."""
        # Re-apply checkbox style on theme change
        self.list_widget.setStyleSheet(StyleHelper.get_checkbox_style())
        # Model handles color updates automatically

    def set_data(self, events: List[Event], entities: List[Entity]) -> None:
        """Sets the data to display in the list.

        Args:
            events (List[Event]): List of events to display.
            entities (List[Entity]): List of entities to display.

        """
        self._events = events
        self._entities = entities

        self._render_list()

    def set_category_assignments(self, assignments: dict[str, int]) -> None:
        """Forward the current world's presentation snapshot to the source model."""
        self._model.set_category_assignments(assignments)

    def apply_lore_effects(self, effects: list[LoreMutationEffect]) -> None:
        """Apply worker-confirmed lore mutations without resetting the list."""
        deletions = [effect for effect in effects if effect["operation"] == "delete"]
        names = (
            {
                (kind, obj.id): obj.name
                for kind, objects in (
                    ("event", self._events),
                    ("entity", self._entities),
                )
                for obj in objects
            }
            if deletions
            else {}
        )
        deleted_names = [
            names.get((effect["object_type"], effect["object_id"]), "item")
            for effect in deletions
        ]
        with self._presentation_update():
            self._apply_lore_rows(effects)
        if deleted_names:
            self._show_deleted_feedback(deleted_names)

    def _show_deleted_feedback(self, names: list[str]) -> None:
        """Show brief, nonmodal feedback only for confirmed deletions."""
        message = (
            f"Deleted '{names[0]}'."
            if len(names) == 1
            else f"Deleted {len(names)} items."
        )
        message += "\n\nUndo with Ctrl+Z."
        self.status_message_requested.emit(
            message.replace("\n\n", " "), COMPLETION_FEEDBACK_TIMEOUT_MS
        )
        self._delete_feedback = AutoClosingMessageBox.notify(self, "Deleted", message)

    def _apply_lore_rows(self, effects: list[LoreMutationEffect]) -> None:
        """Patch complete source rows, leaving all filtering to the proxy."""
        reverse = not self._sort_ascending
        for effect in effects:
            object_id = effect["object_id"]
            item_type = effect["object_type"]
            item: ExplorerItem | None = None
            if item_type == "event":
                self._events = [e for e in self._events if e.id != object_id]
                if effect["operation"] == "upsert":
                    snapshot = effect["snapshot"]
                    assert snapshot is not None
                    event = Event.from_dict(snapshot)
                    self._events.append(event)
                    self._events.sort(key=lambda value: value.date_sort_key())
                    item = ("event", event)
            else:
                self._entities = [e for e in self._entities if e.id != object_id]
                if effect["operation"] == "upsert":
                    snapshot = effect["snapshot"]
                    assert snapshot is not None
                    entity = Entity.from_dict(snapshot)
                    self._entities.append(entity)
                    self._entities.sort(key=lambda value: value.name)
                    item = ("entity", entity)
            # A type-filtered upsert is still a checked object, not a deletion.
            if item is not None or effect["operation"] == "delete":
                self._model.apply_item(
                    item,
                    item_type,
                    object_id,
                    self._get_sort_key,
                    reverse,
                )

        if any(
            effect["operation"] == "delete"
            and (effect["object_type"], effect["object_id"]) == self._active_item
            for effect in effects
        ):
            self._active_item = None
            self._proxy_model.set_active_item(None)
        self._proxy_model.invalidate()

    @contextmanager
    def _presentation_update(self) -> Iterator[None]:
        """Keep model maintenance separate from user navigation gestures."""
        with QSignalBlocker(self.list_widget.selectionModel()):
            yield
            self._sync_active_selection()
        self._update_delete_button_state()

    def set_active_item(self, item_type: str | None, item_id: str | None) -> None:
        """Present an accepted navigation target without changing any filters."""
        with self._presentation_update():
            self._active_item = (item_type, item_id) if item_type and item_id else None
            self._proxy_model.set_active_item(self._active_item)
        index = self.list_widget.currentIndex()
        if index.isValid():
            self.list_widget.scrollTo(index)

    def set_authoring_scope(self, scope: AuthoringScope) -> None:
        """Refresh visible rows while keeping the active object pinned."""
        with self._presentation_update():
            self._proxy_model.set_authoring_scope(scope)

    def _sync_active_selection(self) -> None:
        """Restore only the accepted target, never an incidental current row."""
        index = QModelIndex()
        found_source = (
            self._model.find_item_index(*self._active_item)
            if self._active_item is not None
            else None
        )
        if found_source is not None:
            index = self._proxy_model.mapFromSource(found_source)
        self.list_widget.selectionModel().clear()
        self.list_widget.setCurrentIndex(index)
        has_items = self._proxy_model.rowCount() > 0
        self.list_widget.setVisible(has_items)
        self.empty_state.setVisible(not has_items)
        self._refresh_sample_offer()

    def offer_sample_world(self, offered: bool) -> None:
        """Let an empty world point to the sample shipped with Kraken."""
        self._sample_world_offered = offered
        self._refresh_sample_offer()

    def _refresh_sample_offer(self) -> None:
        """Offer the sample for an empty world, not for a filter without matches."""
        self.btn_sample_world.setVisible(
            self._sample_world_offered and not self._events and not self._entities
        )

    def _get_sort_key(self, item_tuple: ExplorerItem) -> str | float:
        """Return the current Explorer sort key for one item."""
        item_type, obj = item_tuple
        sort_field = self.sort_combo.currentText()
        reverse = not self._sort_ascending
        if sort_field == "Name":
            return obj.name.lower()
        if sort_field == "Created":
            return getattr(obj, "created_at", 0) or 0
        if sort_field == "Lore Date":
            if item_type == "event":
                return getattr(obj, "lore_date", float("inf")) or float("inf")
            return float("inf") if not reverse else float("-inf")
        if sort_field == "Type":
            object_type = getattr(obj, "type", "")
            return object_type.lower() if isinstance(object_type, str) else ""
        return obj.name.lower()

    def set_calendar_converter(self, converter: Optional[CalendarConverter]) -> None:
        """Sets the calendar converter for formatting lore dates.

        Args:
            converter: CalendarConverter instance or None.

        """
        self._calendar_converter = converter
        self._model.set_calendar_converter(converter)
        # Model triggers dataChanged automatically

    @Slot()
    @Slot()
    def _request_clear_filters(self) -> None:
        """Requests clearing backend filters."""
        self.clear_filter_requested.emit()

    def set_filter_active(self, active: bool) -> None:
        """Updates the filter button appearance to indicate active filter.

        Args:
            active: True if a filter is currently applied.

        """
        if active:
            from src.core.theme_manager import ThemeManager

            theme = ThemeManager().get_theme()
            self.btn_filter.setStyleSheet(
                f"background-color: {theme['surface']}; "
                f"border: 2px solid {theme['primary']}; font-weight: bold;"
            )
            self.btn_filter.setText("Filter (Active)")
        else:
            self.btn_filter.setStyleSheet("")
            self.btn_filter.setText("Filter...")

    def set_advanced_filter(self, config: dict) -> None:
        """Sets the advanced filter configuration (tags) and re-renders the list.

        Args:
            config: Filter configuration dict with 'include', 'include_mode', 'exclude',
                    'exclude_mode' keys.

        """
        self._advanced_filter_config = config or {}
        has_filter = bool(config.get("include") or config.get("exclude"))
        self.set_filter_active(has_filter)
        with self._presentation_update():
            self._proxy_model.set_advanced_filter(config)

    def get_advanced_filter_config(self) -> Dict[str, Any]:
        """Returns the current advanced filter configuration.

        Returns:
            Dict[str, Any]: Filter configuration dictionary containing:
                - 'include' (List[str], optional): Tags to include
                - 'exclude' (List[str], optional): Tags to exclude
                - Additional filter criteria as needed

        """
        return self._advanced_filter_config

    # _clear_filters removed as it's replaced by backend refresh

    def _render_list(self) -> None:
        """Render complete sorted source data without navigating on refresh."""
        with self._presentation_update():
            self._proxy_model.set_filter_mode(self.filter_combo.currentText())
            items: list[ExplorerItem] = [
                *(("entity", item) for item in self._entities),
                *(("event", item) for item in self._events),
            ]
            items.sort(key=self._get_sort_key, reverse=not self._sort_ascending)
            self._model.set_items(items)
            self._proxy_model.invalidate()

    @Slot(str)
    @Slot(str)
    def _on_search_text_changed(self, text: str) -> None:
        """Handles search bar text changes for live filtering.

        Args:
            text (str): The search text.

        """
        self._search_term = text.lower().strip()
        with self._presentation_update():
            self._proxy_model.set_search_term(self._search_term)

    @Slot(str)
    @Slot(str)
    def _on_filter_changed(self, text: str) -> None:
        """Handles filter combo box changes.

        Args:
            text (str): The selected filter text.

        """
        self._render_list()

    @Slot(str)
    def _on_sort_changed(self, text: str) -> None:
        """Handles sort combo box changes.

        Args:
            text (str): The selected sort field.

        """
        self._render_list()

    @Slot()
    def _toggle_sort_direction(self) -> None:
        """Toggles between ascending and descending sort order."""
        self._sort_ascending = not self._sort_ascending

        from src.core.theme_manager import ThemeManager
        from src.gui.utils.icon_loader import load_icon

        theme = ThemeManager().get_theme()
        text_dim = theme.get("text_dim", "#808080")

        icon_path = (
            "default_assets/icons/ui_icons/arrow_up.svg"
            if self._sort_ascending
            else "default_assets/icons/ui_icons/arrow_down.svg"
        )
        self.btn_sort_dir.setIcon(load_icon(icon_path, color=text_dim))

        self._render_list()

    @Slot(bool)
    def _on_hashed_colors_toggled(self, checked: bool) -> None:
        """Handles toggling the hashed colors mode.

        Args:
            checked: The toggle state of the button.
        """
        self._model.set_use_hashed_colors(checked)

    @Slot()
    def _show_context_menu(self, position: Any) -> None:
        """Show context menu for the selected list item.

        Args:
            position: The position where the context menu was requested.

        """
        index = self.list_widget.indexAt(position)
        if not index.isValid():
            return

        source_index = self._proxy_model.mapToSource(index)
        item_id = self._model.data(source_index, ExplorerModel.ItemIdRole)
        item_type = self._model.data(source_index, ExplorerModel.ItemTypeRole)
        item_name = self._model.data(source_index, ExplorerModel.ItemNameRole)

        if not item_id or not item_type:
            return

        menu = declare_inspection(
            QMenu(self),
            "src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-menu|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-menu",
        )
        export_action = declare_inspection(
            menu.addAction("Export to Obsidian (.md)..."),
            "src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-export-action|explorer.browsing|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-export-action",
        )
        menu.addSeparator()
        delete_action = declare_inspection(
            menu.addAction("Delete"),
            "src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-delete-action|authoring.delete|help-inspect-src-gui-widgets-unified-list-unifiedlistwidget-show-context-menu-delete-action",
        )
        action = self._execute_context_menu(
            menu,
            self.list_widget.viewport().mapToGlobal(position),
        )

        if action == export_action:
            self.export_obsidian_requested.emit(item_type, item_id)
        elif action == delete_action:
            self._delete_items([(item_type, item_id, item_name or "Unknown")])

    @staticmethod
    def _execute_context_menu(menu: QMenu, global_position: Any) -> Any:
        """Execute a prepared context menu and return its selected action."""
        return menu.exec(global_position)

    @Slot()
    def _on_selection_changed(self) -> None:
        """Handles item selection changes in the list."""
        selection_model = self.list_widget.selectionModel()
        if not selection_model:
            return

        selected_indexes = selection_model.selectedIndexes()

        if selected_indexes:
            # Collect all selected items for multi-selection signal
            selected_data = []
            for index in selected_indexes:
                # Map through proxy to source
                source_index = self._proxy_model.mapToSource(index)
                item_id = self._model.data(source_index, ExplorerModel.ItemIdRole)
                item_type = self._model.data(source_index, ExplorerModel.ItemTypeRole)
                if item_id and item_type:
                    selected_data.append((item_type, item_id))

            # Emit multi-selection signal
            self.items_selected.emit(selected_data)

            # Backward compatibility: emit single selection for first item
            if selected_data:
                first_type, first_id = selected_data[0]
                self.item_selected.emit(first_type, first_id)

        self._update_delete_button_state()

    def get_checked_item_ids(self) -> list[str]:
        """Return IDs explicitly checked for multi-item actions."""
        return [item_id for _item_type, item_id in self._model.get_checked_items()]

    def get_checked_items(self) -> list[tuple[str, str]]:
        """Return typed checked identities independently of row navigation."""
        return sorted(self._model.get_checked_items())

    def _update_delete_button_state(self) -> None:
        """Update enable state of delete button based on selection or checks."""
        selection_model = self.list_widget.selectionModel()
        has_selection = selection_model and selection_model.hasSelection()
        has_checks = bool(self._model.get_checked_items())
        self.btn_batch_edit.setEnabled(has_checks)
        self.btn_delete.setEnabled(has_selection or has_checks)

    @Slot()
    def _on_delete_clicked(self) -> None:
        """Handles delete button clicks for single or multiple items."""

        selection_model = self.list_widget.selectionModel()
        if not selection_model:
            return

        # Try checked items first for multi-select
        checked_items = self._model.get_checked_items()
        items_to_delete: list[tuple[str, str, str]] = []

        if checked_items:
            for item_type, item_id in checked_items:
                # Find in cache to get name
                name = "Unknown"
                if item_type == "event":
                    event = next((e for e in self._events if e.id == item_id), None)
                    if event is not None:
                        name = event.name
                elif item_type == "entity":
                    entity = next((e for e in self._entities if e.id == item_id), None)
                    if entity is not None:
                        name = entity.name
                else:
                    logger.warning("Ignoring unknown checked item type %r", item_type)
                    continue
                items_to_delete.append((item_type, item_id, name))
        else:
            # Fallback to selection
            selected_indexes = selection_model.selectedIndexes()
            for index in selected_indexes:
                # Map through proxy to source
                source_index = self._proxy_model.mapToSource(index)
                item_id = self._model.data(source_index, ExplorerModel.ItemIdRole)
                item_type = self._model.data(source_index, ExplorerModel.ItemTypeRole)
                item_name = self._model.data(source_index, ExplorerModel.ItemNameRole)
                if item_id and item_type:
                    items_to_delete.append((item_type, item_id, item_name))

        if not items_to_delete:
            return

        self._delete_items(items_to_delete)

    def _delete_items(self, items_to_delete: List[tuple[str, str, str]]) -> None:
        """Emit deletion intent; confirmed effects provide completion feedback.

        Args:
            items_to_delete: Item type, ID, and display name tuples.

        """
        # Proceed with deletion immediately since it's undoable (Unblocking)
        for item_type, item_id, _ in items_to_delete:
            self.delete_requested.emit(item_type, item_id)

    def select_item(
        self, item_type: str, item_id: str, *, reveal_hidden: bool = False
    ) -> bool:
        """Programmatically selects an item in the list. Auto-switches filter if item
        not visible.

        Args:
            item_type (str): "event" or "entity".
            item_id (str): The ID of the item to select.
            reveal_hidden: Clear search and advanced filters if they hide the item.

        Returns:
            Whether the item was selected.

        """

        def find_and_select() -> bool:
            """Inner function to search model and select matching item.

            Searches the model for an item matching the given type and ID,
            then selects and scrolls to it.
            """
            # Find in source model
            source_index = self._model.find_item_index(item_type, item_id)
            if not source_index:
                return False

            # Map to proxy
            proxy_index = self._proxy_model.mapFromSource(source_index)
            if not proxy_index.isValid():
                return False
            if reveal_hidden and proxy_index.data(ExplorerFilterProxyModel.PinnedRole):
                return False

            # Select and scroll
            with QSignalBlocker(self.list_widget.selectionModel()):
                self.list_widget.setCurrentIndex(proxy_index)
                self.list_widget.scrollTo(proxy_index)
            self._update_delete_button_state()
            return True

        if find_and_select():
            return True

        # If not found, check if filter is blocking it
        current_filter = self.filter_combo.currentText()

        # If filter is restrictive, might need to switch
        should_switch = False
        if item_type == "event" and current_filter == "Entities Only":
            should_switch = True
        elif item_type == "entity" and current_filter == "Events Only":
            should_switch = True

        if should_switch:
            # Switch to All Items is safest
            self.filter_combo.setCurrentText("All Items")
            # Signal should trigger _render_list synchronously
            if find_and_select():
                return True

        if reveal_hidden and (self._search_term or self._advanced_filter_config):
            self.search_bar.clear()
            if self._advanced_filter_config:
                self.set_advanced_filter({})
                self.clear_filter_requested.emit()
            if find_and_select():
                return True

        # Clear selection if item truly not found.
        with QSignalBlocker(self.list_widget.selectionModel()):
            self.list_widget.selectionModel().clear()
            self.list_widget.setCurrentIndex(QModelIndex())
        self._update_delete_button_state()
        return False

    def minimumSizeHint(self) -> QSize:
        """Override to prevent dock collapse.

        Returns:
            QSize: Minimum size for usable project explorer.

        """
        return QSize(250, 200)  # Width for list items, height for toolbar + items

    def sizeHint(self) -> QSize:
        """Preferred size for the project explorer.

        Returns:
            QSize: Comfortable working size for browsing items.

        """
        return QSize(350, 500)  # Comfortable browsing size

    def _should_trigger_shortcut(self) -> bool:
        """Checks if a shortcut should overlap with text input.

        Returns:
            bool: True if safe to trigger, False if a text widget is focused.
        """
        from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

        focus_widget = QApplication.focusWidget()
        if focus_widget and isinstance(
            focus_widget, (QTextEdit, QPlainTextEdit, QLineEdit)
        ):
            return False
        return True

    def _create_event_trigger(self) -> None:
        """Trigger event creation if conditions are met."""
        if self._should_trigger_shortcut():
            self.create_event_requested.emit()

    def _create_entity_trigger(self) -> None:
        """Trigger entity creation if conditions are met."""
        if self._should_trigger_shortcut():
            self.create_entity_requested.emit()

    def _create_map_trigger(self) -> None:
        """Trigger map creation if conditions are met."""
        if self._should_trigger_shortcut():
            self.create_map_requested.emit()

"""Map Widget Module.

Main entry point for map visualization. Provides MapWidget wrapper
that combines MapGraphicsView with map management controls.

The map components have been refactored into separate modules for better
maintainability:
- map/marker_item.py - MarkerItem rendering
- map/map_graphics_view.py - Main view with zoom/pan and interaction
- dialogs/icon_picker_dialog.py - Icon selection dialog

Behaviour is composed from focused mixins:
- MapLayerMixin       – Layer tree CRUD & selection sync
- MapTrajectoryMixin  – Trajectory interpolation & clock-mode editing
- MapDrawingMixin     – Path/region drawing toggle & completion
- MapCalibrationMixin – Map-scale configuration & calibration
- MapDialogMixin      – User-facing dialogs (object picker, CRUD confirms)
"""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from html import escape
from typing import Optional, cast

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QKeyEvent,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.calendar import CalendarConverter
from src.core.map import Map
from src.core.marker_appearance import MarkerIconAnchor
from src.core.region_geometry import Geometry
from src.core.settings import WINDOW_SETTINGS_APP, WINDOW_SETTINGS_KEY
from src.core.theme_manager import ThemeManager
from src.core.trajectory_edit import TrajectoryEditSnapshot
from src.gui.mixins.map_calibration_mixin import MapCalibrationMixin
from src.gui.mixins.map_dialog_mixin import MapDialogMixin
from src.gui.mixins.map_drawing_mixin import MapDrawingMixin
from src.gui.mixins.map_layer_mixin import MapLayerMixin
from src.gui.mixins.map_nesting_mixin import MapNestingMixin
from src.gui.mixins.map_trajectory_mixin import MapTrajectoryMixin
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.compact_date_widget import CompactDateWidget
from src.gui.widgets.empty_state_widget import EmptyStateWidget
from src.gui.widgets.map.border_trace_controls import BorderTraceControls
from src.gui.widgets.map.control_enter import handle_control_enter
from src.gui.widgets.map.feature_actions import FeatureActionPresenter
from src.gui.widgets.map.feature_items import PathItem, RegionItem
from src.gui.widgets.map.layer_navigation_focus import LayerNavigationFocus
from src.gui.widgets.map.map_graphics_view import MapGraphicsView
from src.gui.widgets.map.map_layer_model import MapLayerModel
from src.gui.widgets.map.map_layer_panel import MapLayerPanel
from src.gui.widgets.map.marker_item import MarkerItem
from src.gui.widgets.map.neighbor_region_controls import NeighborRegionControls
from src.gui.widgets.map.raster_legend_widget import RasterLegendWidget
from src.gui.widgets.map.region_edit_tools import RegionEditTools
from src.gui.widgets.menu_section import add_menu_section
from src.gui.widgets.standard_buttons import StandardButton as QPushButton

logger = logging.getLogger(__name__)

_MINIMUM_BREADCRUMB_CHAIN_LENGTH = 2
_SHOW_FOOTPRINTS_KEY = "map/show_footprints"
_SNAP_ENABLED_KEY = "map/snapping_enabled"


class NoLayoutLabel(QWidget):
    """A minimal label that draws text without participating in layout.

    This solves the infinite resize loop where updating text triggers layout
    recalculation, which resizes docks, which triggers more updates.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        """Initialize the scale indicator label.

        Args:
            text: Initial text to display.
            parent: Optional parent widget.
        """
        super().__init__(parent)
        self._text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def setText(self, text: str) -> None:
        """Set the label text without triggering layout recalculation.

        Args:
            text: New text to display.
        """
        if self._text != text:
            self._text = text
            # Trigger paint directly - DO NOT call updateGeometry
            self.update()

    def text(self) -> str:
        """Get the current label text.

        Returns:
            The current text string.
        """
        return self._text

    def sizeHint(self) -> QSize:
        """Get the preferred size hint.

        Returns:
            Fixed size of 50x20 pixels.
        """
        # minimal fixed size
        return QSize(50, 20)

    def minimumSizeHint(self) -> QSize:
        """Get the minimum size hint.

        Returns:
            Minimum size of 50x20 pixels.
        """
        return QSize(50, 20)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the scale indicator text.

        Args:
            event: The paint event.
        """
        from PySide6.QtGui import QColor, QPainter

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Use theme-aware dim text colour
        dim_color = StyleHelper.get_dim_text_color()
        painter.setPen(QColor(dim_color))

        rect = self.rect().adjusted(0, 0, -5, 0)  # Padding right
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            self._text,
        )


class MapWidget(
    MapLayerMixin,
    MapTrajectoryMixin,
    MapDrawingMixin,
    MapCalibrationMixin,
    MapNestingMixin,
    MapDialogMixin,
    QWidget,
):
    """Container widget for the map view.

    Behaviour is composed from focused mixins (see module docstring).
    This class owns the signals, the ``__init__`` setup, and the
    remaining thin orchestration methods that glue the mixins together.

    Signals:
        marker_position_changed: Emitted when a marker is moved by the user.
                                Args: (marker_id: str, x: float, y: float)
                                Coordinates are normalized [0.0, 1.0].
    """

    marker_position_changed = Signal(str, float, float)
    marker_clicked = Signal(str, str)
    open_inspector_requested = Signal(str, str)  # object_type, object_id
    # map_created carries (file_path, name) after user completes dialogs
    map_created = Signal(str, str)
    # map_deleted carries map_id after user confirms
    map_deleted = Signal(str)
    marker_scene_updated = Signal(str)
    map_selection_requested = Signal(str)
    map_selected = Signal(str)  # map_id
    # marker_created carries (map_id, obj_id, obj_type, name, x, y)
    marker_created = Signal(str, str, str, str, float, float)
    # marker_delete_confirmed carries marker_id after user confirms
    marker_delete_confirmed = Signal(str)
    change_marker_color_requested = Signal(str, str)  # marker_id, new_color_hex
    marker_visual_style_changed = Signal(str, dict)  # marker_id, style overrides
    marker_appearance_changed = Signal(str, dict)  # marker_id, full appearance
    marker_drop_requested = Signal(str, str, str, float, float)  # id, type, name, x, y
    # feature_created carries (map_id, obj_id, obj_type, name, feature_type, geometry)
    feature_created = Signal(str, str, str, str, str, list)
    feature_style_changed = Signal(str, dict)  # marker_id, new style
    feature_geometry_changed = Signal(str, object)  # marker_id, new geometry
    feature_geometry_edit_requested = Signal(str)
    feature_base_geometry_edit_requested = Signal(str)
    feature_geometry_manage_requested = Signal(str)
    feature_geometry_apply_requested = Signal()
    feature_geometry_cancel_requested = Signal()
    trajectory_edit_requested = Signal(str)
    trajectory_keyframe_selected = Signal(str)
    trajectory_keyframe_moved = Signal(str, float, float)
    trajectory_midpoint_insert_requested = Signal(str, str, float, float)
    trajectory_second_destination_moved = Signal(float, float)
    trajectory_second_destination_placed = Signal()
    trajectory_accept_second_location_requested = Signal()
    trajectory_add_location_requested = Signal()
    trajectory_delete_selected_requested = Signal()
    trajectory_apply_requested = Signal()
    trajectory_cancel_requested = Signal()
    trajectory_discard_reload_requested = Signal()
    trajectory_date_edit_requested = Signal(str)
    trajectory_date_use_playhead_requested = Signal()
    trajectory_date_value_changed = Signal(float)
    trajectory_date_step_requested = Signal(float)
    trajectory_date_edit_done_requested = Signal()
    trajectory_date_edit_cancel_requested = Signal()
    trajectory_shift_later_requested = Signal()
    trajectory_arrival_mode_changed = Signal(str)
    trajectory_speed_anchor_requested = Signal(str)
    trajectory_speed_anchor_clear_requested = Signal()
    trajectory_speed_equalize_requested = Signal(str)
    trajectory_speed_equalize_whole_requested = Signal()
    trajectory_speed_equalization_apply_requested = Signal()
    trajectory_speed_equalization_cancel_requested = Signal()
    trajectory_make_route_point_requested = Signal()
    trajectory_make_timed_location_requested = Signal()
    trajectory_make_intermediate_automatic_requested = Signal(str)
    jump_to_time_requested = Signal(float)  # target_time
    map_settings_changed = Signal(dict)  # Map attribute updates for persistence
    # Map nesting (master / detail) signals
    make_map_independent_requested = Signal(str)
    placement_requested = Signal(str)
    preserve_map_position_requested = Signal(str, str)
    set_master_map_requested = Signal(str)  # map_id
    register_detail_map_requested = Signal(
        str, str, dict
    )  # detail_id, parent_id, registration
    edit_footprint_requested = Signal(str)  # detail_map_id (Phase 3)
    # Layer operations (routed through the command stack)
    layer_tree_changed = Signal()  # auto-persist hook
    layer_opacity_change_requested = Signal(
        str, float, float
    )  # node_id, opacity, old_opacity
    layer_rename_requested = Signal(str, str)  # node_id, new_name
    layer_delete_feature_requested = Signal(
        str, str
    )  # object_id, layer_type of deleted leaf
    layer_properties_changed = Signal(str, dict)
    create_raster_layer_requested = Signal(
        str, int, int, str, int, str, object, object, str
    )  # name,w,h,mode,def,import_path,display_min,display_max,unit
    raster_edit_requested = Signal(str)  # node_id — start raster editing
    raster_edit_stopped = Signal()  # stop raster editing
    raster_stroke_completed = Signal(str, object)  # node_id, tile patches
    raster_value_probed = Signal(str, object, float, float)  # node_id, sample, x, y
    raster_palette_edit_requested = Signal(str)  # node_id

    # Emitted when inline entity/event creation is requested from a map feature.
    create_entity_requested = Signal(str, str, str)  # new_id, name, entity_type
    create_event_requested = Signal(str, str)  # new_id, name
    # Atomic lightweight object creation plus point-marker placement.
    marker_object_creation_requested = Signal(
        str, str, str, str, str, float, float
    )  # map_id, new_id, object_type, name, entity_type, x, y

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Initializes the MapWidget.

        Args:
            parent: Parent widget.

        """
        super().__init__(parent)

        # Expanding policy prevents dock collapse during resize.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # Create view
        self.view = declare_inspection(
            MapGraphicsView(self),
            "view.src-gui-widgets-map-widget-mapwidget-init-self-view|map.features|help-inspect-view-src-gui-widgets-map-widget-mapwidget-init-self-view",
        )
        self._map_view_settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        self.view.set_footprints_visible(
            bool(self._map_view_settings.value(_SHOW_FOOTPRINTS_KEY, True, type=bool))
        )
        self._feature_geometry_edit_pending = False
        self._feature_geometry_apply_available = True
        self._feature_geometry_draft_error = ""
        self._accepted_map_id: str | None = None
        self.edit_transition_handler: (
            Callable[[str, Callable[[], None]], None] | None
        ) = None

        # Layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        StyleHelper.apply_panel_spacing(layout)
        self._build_toolbar(layout)

        self._build_breadcrumb(layout)
        from src.gui.widgets.map.footprint_controls import FootprintControls

        self.footprint_controls = FootprintControls(self.view, self)
        layout.addWidget(self.footprint_controls)
        self._build_trajectory_edit_strip(layout)
        self._build_feature_geometry_edit_strip(layout)
        self.border_trace_controls = BorderTraceControls(self.view, self)
        layout.addWidget(self.border_trace_controls)
        self.neighbor_region_controls = NeighborRegionControls(self)
        layout.addWidget(self.neighbor_region_controls)
        self.neighbor_region_controls.changed.connect(self._update_mode_indicator)

        self._build_trajectory_date_panel(layout)

        self._build_trajectory_segment_panel(layout)

        self._build_trajectory_speed_panel(layout)

        self._build_map_content(layout)

        self.feature_actions = FeatureActionPresenter(
            self.view,
            self.layer_panel,
            self.get_selected_map_id,
            self.request_edit_transition,
            self._update_feature_actions,
        )
        self.feature_actions_menu.aboutToShow.connect(
            lambda: self.feature_actions.populate(self.feature_actions_menu)
        )
        self.marker_scene_updated.connect(self.feature_actions.scene_ready)

        self._apply_theme_styles()
        connect_theme(self, self._on_theme_changed)
        self._connect_view_signals()
        self._connect_layer_panel_signals()
        self._connect_raster_signals()

        self._maps_data: list[Map] = []  # List of maps for selector
        self._playhead_time: float = 0.0  # Current playhead time from Timeline
        self._current_time: float = 0.0  # Story's "Now" time from Timeline
        self._calendar_converter: CalendarConverter | None = None

        self._active_trajectories: dict[str, list] = {}  # marker_id -> list[Keyframe]
        self._active_trajectory_segment_modes: dict[str, dict] = {}
        self._base_marker_positions: dict[str, tuple[float, float]] = {}
        self._trajectory_edit_marker_id: str | None = None
        self._trajectory_edit_keyframes: list = []
        self._trajectory_edit_segment_modes: dict = {}
        self._trajectory_edit_snapshot: TrajectoryEditSnapshot | None = None
        self._trajectory_edit_pending = False
        self._selected_marker_id: Optional[str] = None

        # Entity/event caches for the object-selection dialog
        self._cached_entities: list = []
        self._cached_events: list = []

        # Update all markers with active trajectories
        self._update_trajectory_positions()

    def _build_map_content(self, layout: QVBoxLayout) -> None:
        """Build the map/layer splitter, overlays, and compact status row."""
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.addWidget(self.view)
        self.layer_panel = MapLayerPanel(self)
        self._splitter.addWidget(self.layer_panel)
        self._splitter.setStretchFactor(0, 4)
        self._splitter.setStretchFactor(1, 1)
        layout.addWidget(self._splitter, 1)
        self.empty_state = EmptyStateWidget(
            title="No Map Available",
            description="Create or select a map to start exploring.",
            parent=self,
        )
        declare_inspection(
            self.empty_state.add_action(
                "Create Map", self._on_create_map_clicked, primary=True
            ),
            "empty.MapWidget._build_map_content.351|map.features|help-inspect-empty-mapwidget-build-map-content-351",
        )
        layout.addWidget(self.empty_state)
        self._layer_model: Optional[MapLayerModel] = None
        self.overlay_banner = QLabel(self.view)
        self.overlay_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.overlay_banner.setStyleSheet(StyleHelper.get_overlay_banner_style())
        self.overlay_banner.hide()
        self.legend_overlay = RasterLegendWidget(self.view)
        self.legend_overlay.setMaximumWidth(360)
        self.legend_overlay.setStyleSheet(StyleHelper.get_legend_overlay_style())
        self.legend_overlay.hide()
        self.map_edit_action_bar = QFrame(self.view)
        action_layout = QHBoxLayout(self.map_edit_action_bar)
        action_layout.setContentsMargins(6, 4, 6, 4)
        action_layout.setSpacing(6)
        self.btn_confirm_map_edit = declare_inspection(
            QPushButton("Confirm"),
            "src-gui-widgets-map-widget-mapwidget-build-map-content-self-btn-confirm-map-edit|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-content-self-btn-confirm-map-edit",
        )
        self.btn_confirm_map_edit.setToolTip("Confirm this map edit (Enter)")
        self.btn_confirm_map_edit.clicked.connect(self.confirm_active_session)
        action_layout.addWidget(self.btn_confirm_map_edit)
        self.btn_cancel_map_edit = declare_inspection(
            QPushButton("Cancel"),
            "src-gui-widgets-map-widget-mapwidget-build-map-content-self-btn-cancel-map-edit|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-content-self-btn-cancel-map-edit",
        )
        self.btn_cancel_map_edit.setToolTip("Discard this map edit (Esc)")
        self.btn_cancel_map_edit.clicked.connect(self.cancel_active_session)
        action_layout.addWidget(self.btn_cancel_map_edit)
        self.map_edit_action_bar.hide()
        coord_label = NoLayoutLabel("Ready")
        self.coord_label = coord_label
        coord_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._build_map_status_row(layout, coord_label)

    def _build_map_status_row(
        self, layout: QVBoxLayout, coord_label: NoLayoutLabel
    ) -> None:
        """Build coordinate, zoom, and temporal-status controls below the map."""
        self.map_status_row = QWidget(self)
        status_layout = QHBoxLayout(self.map_status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.addWidget(coord_label, 1)
        self.zoom_label = QLabel("Zoom: 1.00×")
        self.zoom_label.setToolTip("Zoom relative to Fit to View")
        status_layout.addWidget(self.zoom_label)
        self.temporal_outside_button = declare_inspection(
            QPushButton("0 features outside this date"),
            "src-gui-widgets-map-widget-mapwidget-build-map-status-row-self-temporal-outside-button|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-status-row-self-temporal-outside-button",
        )
        self.temporal_outside_button.setCheckable(True)
        self.temporal_outside_button.setVisible(False)
        self.temporal_outside_button.setToolTip(
            "Filter the Layers panel to features outside the current date"
        )
        self.temporal_outside_button.toggled.connect(
            self.layer_panel.set_temporal_filter_enabled
        )
        status_layout.addWidget(self.temporal_outside_button)
        self.map_status_row.setFixedHeight(
            max(
                coord_label.sizeHint().height(),
                self.zoom_label.sizeHint().height(),
                self.temporal_outside_button.sizeHint().height(),
            )
        )
        layout.addWidget(self.map_status_row)

    def _build_toolbar(self, layout: QVBoxLayout) -> None:
        """Build the map toolbar from focused control groups."""
        self.toolbar = QToolBar(self)
        self.toolbar.setStyleSheet(StyleHelper.get_toolbar_spacing_style())
        layout.addWidget(self.toolbar)
        self._breadcrumb_parent_id: Optional[str] = None
        self._build_map_management_controls()
        self._build_inspector_control()
        self._build_feature_actions_control()
        self.toolbar.addSeparator()
        self._build_viewport_controls()
        self.toolbar.addSeparator()
        self._build_drawing_controls()
        self.toolbar.addSeparator()
        self._build_view_toggle_controls()
        self.toolbar.addSeparator()
        self._build_mode_controls()

    def _build_inspector_control(self) -> None:
        """Expose deliberate opening, including in the toolbar overflow menu."""
        self.open_inspector_action = declare_inspection(
            QAction("Open in inspector", self),
            "src-gui-widgets-map-widget-mapwidget-build-inspector-control-self-open-inspector-action|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-inspector-control-self-open-inspector-action",
        )
        self.open_inspector_action.setToolTip(
            "Select a map feature to open its entity or event in the inspector"
        )
        self.open_inspector_action.setEnabled(False)
        self.open_inspector_action.triggered.connect(self._open_selected_inspector)
        self.toolbar.addAction(self.open_inspector_action)
        self.btn_open_inspector = cast(
            QToolButton, self.toolbar.widgetForAction(self.open_inspector_action)
        )
        self.btn_open_inspector.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )

    def _build_feature_actions_control(self) -> None:
        """Expose labeled feature actions through native toolbar overflow."""
        self.feature_actions_menu = declare_inspection(
            QMenu(self),
            "src-gui-widgets-map-widget-mapwidget-build-feature-actions-control-self-feature-actions-menu|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-feature-actions-control-self-feature-actions-menu",
        )
        self.feature_actions_action = declare_inspection(
            QAction("Feature actions", self),
            "src-gui-widgets-map-widget-mapwidget-build-feature-actions-control-self-feature-actions-action|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-feature-actions-control-self-feature-actions-action",
        )
        self.feature_actions_action.setMenu(self.feature_actions_menu)
        self.feature_actions_action.setEnabled(False)
        self.feature_actions_action.setToolTip("Select a map feature")
        self.toolbar.addAction(self.feature_actions_action)
        self.btn_feature_actions = cast(
            QToolButton, self.toolbar.widgetForAction(self.feature_actions_action)
        )
        self.btn_feature_actions.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        self.btn_feature_actions.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )

    def _update_feature_actions(self) -> None:
        """Refresh visible action availability without changing authoring context."""
        context = self.feature_actions.context()
        self.feature_actions_action.setEnabled(context is not None)
        self.feature_actions_action.setToolTip(
            self.layer_panel.btn_feature_actions.toolTip()
        )
        self._update_inspector_action()

    def _selected_inspector_target(self) -> tuple[str, str] | None:
        """Return the selected visible feature's underlying object identity."""
        if not hasattr(self, "feature_actions"):
            return None
        target = self.feature_actions.target
        context = self.feature_actions.context()
        if target is None or context is None or context.locked:
            return None
        item = self.view.find_item_by_id(target.object_id)
        if isinstance(item, (MarkerItem, PathItem, RegionItem)):
            if item.isVisible() and item.object_type in {"entity", "event"}:
                return item.object_type, item.marker_id
        return None

    def _open_selected_inspector(self) -> None:
        """Emit explicit opening for the current selection, never a stale target."""
        target = self._selected_inspector_target()
        if target is not None:
            self.open_inspector_requested.emit(*target)

    def _update_inspector_action(self) -> None:
        """Keep availability aligned with selection and temporal visibility."""
        self.open_inspector_action.setEnabled(
            self._selected_inspector_target() is not None
        )

    def _build_breadcrumb(self, layout: QVBoxLayout) -> None:
        """Build the optional master/detail navigation breadcrumb."""
        breadcrumb_row = QWidget(self)
        breadcrumb_layout = QHBoxLayout(breadcrumb_row)
        breadcrumb_layout.setContentsMargins(8, 2, 8, 2)
        breadcrumb_layout.setSpacing(6)
        self.btn_parent = declare_inspection(
            QPushButton("Parent map"),
            "src-gui-widgets-map-widget-mapwidget-build-breadcrumb-self-btn-parent|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-breadcrumb-self-btn-parent",
        )
        self.btn_parent.setToolTip("Navigate to parent map")
        self.btn_parent.clicked.connect(self._on_navigate_to_parent)
        self.btn_parent.hide()
        breadcrumb_layout.addWidget(self.btn_parent)
        self.breadcrumb_label = QLabel()
        self.breadcrumb_label.setWordWrap(True)
        self.breadcrumb_label.setTextFormat(Qt.TextFormat.RichText)
        self.breadcrumb_label.setOpenExternalLinks(False)
        self.breadcrumb_label.linkActivated.connect(self.select_map)
        self.breadcrumb_label.setToolTip("Nesting path — click a segment to navigate")
        self.breadcrumb_label.hide()
        breadcrumb_layout.addWidget(self.breadcrumb_label)
        breadcrumb_layout.addStretch(1)
        breadcrumb_row.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._breadcrumb_row = breadcrumb_row
        self._breadcrumb_row.hide()
        layout.addWidget(self._breadcrumb_row)

    def _build_trajectory_edit_strip(self, layout: QVBoxLayout) -> None:
        """Build controls for applying or discarding trajectory edits."""
        self.trajectory_edit_strip = QFrame(self)
        self.trajectory_edit_strip.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.trajectory_edit_strip.setStyleSheet(StyleHelper.get_frame_style())
        edit_layout = QHBoxLayout(self.trajectory_edit_strip)
        edit_layout.setContentsMargins(8, 4, 8, 4)
        edit_layout.setSpacing(8)
        self.trajectory_edit_label = QLabel("Edit Trajectory")
        self.trajectory_keyframe_label = QLabel()
        self.trajectory_validation_label = QLabel()
        edit_layout.addWidget(self.trajectory_edit_label)
        edit_layout.addWidget(self.trajectory_keyframe_label)
        edit_layout.addWidget(self.trajectory_validation_label, 1)
        self.btn_delete_trajectory_keyframe = declare_inspection(
            QPushButton("Delete"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-delete-trajectory-keyframe|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-delete-trajectory-keyframe",
        )
        self.btn_delete_trajectory_keyframe.setStyleSheet(
            StyleHelper.get_ghost_destructive_button_style()
        )
        self.btn_delete_trajectory_keyframe.clicked.connect(
            self._request_trajectory_keyframe_deletion
        )
        edit_layout.addWidget(self.btn_delete_trajectory_keyframe)
        self.btn_add_trajectory_location = declare_inspection(
            QPushButton("Add Location"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-add-trajectory-location|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-add-trajectory-location",
        )
        self.btn_add_trajectory_location.setToolTip(
            "Add a dated location at the current playhead."
        )
        self.btn_add_trajectory_location.clicked.connect(
            self.trajectory_add_location_requested.emit
        )
        edit_layout.addWidget(self.btn_add_trajectory_location)
        self.btn_accept_second_trajectory_location = declare_inspection(
            QPushButton("Accept Second Location"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-accept-second-trajectory-location|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-edit-strip-self-btn-accept-second-trajectory-location",
        )
        self.btn_accept_second_trajectory_location.setToolTip(
            "Add the destination marker at the current later playhead date."
        )
        self.btn_accept_second_trajectory_location.setStyleSheet(
            StyleHelper.get_primary_button_style()
        )
        self.btn_accept_second_trajectory_location.clicked.connect(
            self.trajectory_accept_second_location_requested.emit
        )
        self.btn_accept_second_trajectory_location.hide()
        edit_layout.addWidget(self.btn_accept_second_trajectory_location)
        self._build_trajectory_commit_buttons(edit_layout)
        self.trajectory_edit_strip.hide()
        layout.addWidget(self.trajectory_edit_strip)

    def _build_trajectory_commit_buttons(self, edit_layout: QHBoxLayout) -> None:
        """Build reload, apply, and cancel buttons for trajectory edits."""
        self.btn_reload_trajectory = declare_inspection(
            QPushButton("Discard & Reload"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-reload-trajectory|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-reload-trajectory",
        )
        self.btn_reload_trajectory.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_reload_trajectory.clicked.connect(
            self.trajectory_discard_reload_requested.emit
        )
        self.btn_reload_trajectory.hide()
        edit_layout.addWidget(self.btn_reload_trajectory)
        self.btn_apply_trajectory = declare_inspection(
            QPushButton("Apply"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-apply-trajectory|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-apply-trajectory",
        )
        self.btn_apply_trajectory.setStyleSheet(StyleHelper.get_primary_button_style())
        self.btn_apply_trajectory.clicked.connect(self.trajectory_apply_requested.emit)
        edit_layout.addWidget(self.btn_apply_trajectory)
        self.btn_cancel_trajectory = declare_inspection(
            QPushButton("Cancel"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-cancel-trajectory|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-commit-buttons-self-btn-cancel-trajectory",
        )
        self.btn_cancel_trajectory.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_cancel_trajectory.clicked.connect(
            self.trajectory_cancel_requested.emit
        )
        edit_layout.addWidget(self.btn_cancel_trajectory)

    def _request_trajectory_keyframe_deletion(self) -> None:
        """Confirm destructive final-keyframe deletion before emitting intent."""
        snapshot = self._trajectory_edit_snapshot
        if snapshot is not None and snapshot["keyframe_count"] == 1:
            reply = QMessageBox.question(
                self,
                "Delete Trajectory?",
                "This is the final trajectory location. Applying this edit will "
                "remove the trajectory. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.trajectory_delete_selected_requested.emit()

    def _build_feature_geometry_edit_strip(self, layout: QVBoxLayout) -> None:
        """Build controls for applying or cancelling geometry edits."""
        self.feature_geometry_edit_strip = QFrame(self)
        self.feature_geometry_edit_strip.setStyleSheet(StyleHelper.get_frame_style())
        geometry_layout = QVBoxLayout(self.feature_geometry_edit_strip)
        heading = QHBoxLayout()
        geometry_layout.setContentsMargins(8, 4, 8, 4)
        self.feature_geometry_edit_label = QLabel("Edit Geometry")
        self.feature_geometry_edit_source = QLabel("")
        self.feature_geometry_edit_label.setWordWrap(True)
        heading.addWidget(self.feature_geometry_edit_label)
        self.feature_geometry_edit_source.setWordWrap(True)
        heading.addWidget(self.feature_geometry_edit_source, 1)
        geometry_layout.addLayout(heading)
        self.geometry_draft_feedback = QLabel(self.feature_geometry_edit_strip)
        self.geometry_draft_feedback.setWordWrap(True)
        self.geometry_draft_feedback.hide()
        geometry_layout.addWidget(self.geometry_draft_feedback)
        self.region_edit_tools = RegionEditTools(
            self.view, self.feature_geometry_edit_strip
        )
        self.region_edit_tools.mode_changed.connect(self._update_mode_indicator)
        geometry_layout.addWidget(self.region_edit_tools)
        self.btn_smooth_path = self._build_smooth_path_button()
        geometry_layout.addWidget(
            self.btn_smooth_path, alignment=Qt.AlignmentFlag.AlignLeft
        )
        self.btn_geometry_discard_reload = declare_inspection(
            QPushButton("Discard and reload", self),
            "src-gui-widgets-map-widget-mapwidget-build-feature-geometry-edit-strip-self-btn-geometry-discard-reload|map.historical-geometry|help-inspect-src-gui-widgets-map-widget-mapwidget-build-feature-geometry-edit-strip-self-btn-geometry-discard-reload",
        )
        self.btn_geometry_discard_reload.setStyleSheet(
            StyleHelper.get_action_role_style("destructive")
        )
        self.btn_geometry_discard_reload.clicked.connect(
            self.feature_geometry_cancel_requested.emit
        )
        self.btn_geometry_discard_reload.hide()
        geometry_layout.addWidget(self.btn_geometry_discard_reload)
        self.feature_geometry_edit_strip.hide()
        layout.addWidget(self.feature_geometry_edit_strip)

    def _build_smooth_path_button(self) -> QPushButton:
        """Expose subdivision only within a path geometry edit."""
        button = declare_inspection(
            QPushButton("Smooth Path", self.feature_geometry_edit_strip),
            "map-smooth-path|map.historical-geometry|help-inspect-map-smooth-path",
        )
        button.hide()
        button.clicked.connect(self.view._vertex_editor.smooth_path)
        self.view.feature_geometry_preview_changed.connect(
            self._update_smooth_path_button
        )
        return button

    @Slot()
    def _update_smooth_path_button(self) -> None:
        """Match the action's availability to the current geometry draft."""
        editor = self.view._vertex_editor
        self.btn_smooth_path.setVisible(editor.editing_path() is not None)
        if self._feature_geometry_edit_pending:
            explanation = "Wait for the current edit to save."
        elif not self._feature_geometry_apply_available:
            explanation = "Discard and reload changes made elsewhere."
        elif not editor.can_smooth_path():
            explanation = "Add or move a vertex to create a corner first."
        else:
            explanation = ""
        self.btn_smooth_path.setEnabled(not explanation)
        self.btn_smooth_path.setToolTip(
            explanation or "Round corners with editable points and keep both endpoints."
        )

    def _build_trajectory_segment_panel(self, layout: QVBoxLayout) -> None:
        """Build the incoming trajectory-segment mode controls."""
        self.trajectory_segment_panel = QFrame(self)
        self.trajectory_segment_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.trajectory_segment_panel.setStyleSheet(StyleHelper.get_frame_style())
        segment_layout = QHBoxLayout(self.trajectory_segment_panel)
        segment_layout.setContentsMargins(8, 4, 8, 4)
        segment_layout.setSpacing(8)
        segment_layout.addWidget(QLabel("Arrival from previous:"))
        self.trajectory_arrival_mode = declare_inspection(
            QComboBox(),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-segment-panel-self-trajectory-arrival-mode|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-segment-panel-self-trajectory-arrival-mode",
        )
        self.trajectory_arrival_mode.addItem("Travel", "linear")
        self.trajectory_arrival_mode.addItem("Relocation", "step")
        self.trajectory_arrival_mode.currentIndexChanged.connect(
            self._on_trajectory_arrival_mode_changed
        )
        segment_layout.addWidget(self.trajectory_arrival_mode)
        self.trajectory_segment_metrics = QLabel()
        segment_layout.addWidget(self.trajectory_segment_metrics, 1)
        self.trajectory_segment_panel.hide()
        layout.addWidget(self.trajectory_segment_panel)

    def _build_trajectory_date_panel(self, layout: QVBoxLayout) -> None:
        """Build trajectory-date feedback and editing controls."""
        self.trajectory_date_panel = QFrame(self)
        self.trajectory_date_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.trajectory_date_panel.setStyleSheet(StyleHelper.get_frame_style())
        date_layout = QVBoxLayout(self.trajectory_date_panel)
        date_layout.setContentsMargins(8, 6, 8, 6)
        date_layout.setSpacing(4)
        self.trajectory_date_feedback = QLabel()
        self.trajectory_date_feedback.setWordWrap(True)
        date_layout.addWidget(self.trajectory_date_feedback)
        self.trajectory_date_constraints = QLabel()
        self.trajectory_date_constraints.setWordWrap(True)
        date_layout.addWidget(self.trajectory_date_constraints)
        self._build_trajectory_date_controls(date_layout)
        self.trajectory_date_panel.setMinimumHeight(
            self.trajectory_date_panel.sizeHint().height()
        )
        self.trajectory_date_panel.hide()
        layout.addWidget(self.trajectory_date_panel)

    def _build_trajectory_date_controls(self, date_layout: QVBoxLayout) -> None:
        """Build controls that mutate the selected trajectory date."""
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        self.trajectory_date_input = CompactDateWidget(self.trajectory_date_panel)
        self.trajectory_date_input.setMinimumWidth(460)
        self.trajectory_date_input.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.trajectory_date_input.value_changed.connect(
            self.trajectory_date_value_changed.emit
        )
        controls.addWidget(self.trajectory_date_input, 1)
        self.btn_trajectory_date_previous = declare_inspection(
            QPushButton("−1 day"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-trajectory-date-previous|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-trajectory-date-previous",
        )
        self.btn_trajectory_date_previous.clicked.connect(
            lambda: self.trajectory_date_step_requested.emit(-1.0)
        )
        controls.addWidget(self.btn_trajectory_date_previous)
        self.btn_trajectory_date_next = declare_inspection(
            QPushButton("+1 day"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-trajectory-date-next|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-trajectory-date-next",
        )
        self.btn_trajectory_date_next.clicked.connect(
            lambda: self.trajectory_date_step_requested.emit(1.0)
        )
        controls.addWidget(self.btn_trajectory_date_next)
        self.btn_shift_trajectory_later = declare_inspection(
            QPushButton("Shift Later"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-shift-trajectory-later|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-shift-trajectory-later",
        )
        self.btn_shift_trajectory_later.setToolTip(
            "Apply this date change to all later locations."
        )
        self.btn_shift_trajectory_later.clicked.connect(
            self.trajectory_shift_later_requested.emit
        )
        controls.addWidget(self.btn_shift_trajectory_later)
        self.btn_edit_trajectory_date = declare_inspection(
            QPushButton("Edit Date"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-edit-trajectory-date|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-controls-self-btn-edit-trajectory-date",
        )
        self.btn_edit_trajectory_date.setStyleSheet(
            StyleHelper.get_primary_button_style()
        )
        self.btn_edit_trajectory_date.clicked.connect(
            self._request_selected_trajectory_date_edit
        )
        controls.addWidget(self.btn_edit_trajectory_date)
        self._build_trajectory_date_mode_controls(controls)
        date_layout.addLayout(controls)

    def _build_trajectory_date_mode_controls(self, controls: QHBoxLayout) -> None:
        """Build playhead, completion, and keyframe-mode date controls."""
        self.trajectory_playhead_value = QLabel()
        self.trajectory_playhead_value.setToolTip(
            "The current date represented by the timeline playhead."
        )
        controls.addWidget(self.trajectory_playhead_value)
        self.btn_trajectory_date_use_playhead = declare_inspection(
            QPushButton("Use Playhead"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-trajectory-date-use-playhead|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-trajectory-date-use-playhead",
        )
        self.btn_trajectory_date_use_playhead.setToolTip(
            "Set this keyframe's date to the current timeline playhead"
        )
        self.btn_trajectory_date_use_playhead.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_trajectory_date_use_playhead.clicked.connect(
            self.trajectory_date_use_playhead_requested.emit
        )
        controls.addWidget(self.btn_trajectory_date_use_playhead)
        self.btn_finish_trajectory_date = declare_inspection(
            QPushButton("Done"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-finish-trajectory-date|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-finish-trajectory-date",
        )
        self.btn_finish_trajectory_date.setStyleSheet(
            StyleHelper.get_primary_button_style()
        )
        self.btn_finish_trajectory_date.clicked.connect(
            self.trajectory_date_edit_done_requested.emit
        )
        controls.addWidget(self.btn_finish_trajectory_date)
        self.btn_cancel_trajectory_date = declare_inspection(
            QPushButton("Cancel Date"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-cancel-trajectory-date|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-cancel-trajectory-date",
        )
        self.btn_cancel_trajectory_date.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_cancel_trajectory_date.clicked.connect(
            self.trajectory_date_edit_cancel_requested.emit
        )
        controls.addWidget(self.btn_cancel_trajectory_date)
        self.btn_make_trajectory_route_point = declare_inspection(
            QPushButton("Make Route Point"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-make-trajectory-route-point|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-make-trajectory-route-point",
        )
        self.btn_make_trajectory_route_point.setToolTip(
            "Calculate this point's date automatically from its travel leg."
        )
        self.btn_make_trajectory_route_point.clicked.connect(
            self.trajectory_make_route_point_requested.emit
        )
        controls.addWidget(self.btn_make_trajectory_route_point)
        self.btn_make_trajectory_timed_location = declare_inspection(
            QPushButton("Make Timed Location"),
            "src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-make-trajectory-timed-location|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-trajectory-date-mode-controls-self-btn-make-trajectory-timed-location",
        )
        self.btn_make_trajectory_timed_location.setToolTip(
            "Keep this point's calculated date as an independently editable date."
        )
        self.btn_make_trajectory_timed_location.clicked.connect(
            self.trajectory_make_timed_location_requested.emit
        )
        controls.addWidget(self.btn_make_trajectory_timed_location)

    def _build_trajectory_speed_panel(self, layout: QVBoxLayout) -> None:
        """Build trajectory speed equalization controls and preview text."""
        self.trajectory_speed_panel = QFrame(self)
        self.trajectory_speed_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.trajectory_speed_panel.setStyleSheet(StyleHelper.get_frame_style())
        speed_layout = QVBoxLayout(self.trajectory_speed_panel)
        speed_layout.setContentsMargins(8, 4, 8, 4)
        speed_layout.setSpacing(4)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.trajectory_speed_feedback = QLabel()
        controls.addWidget(self.trajectory_speed_feedback, 1)
        self._build_speed_anchor_controls(controls)
        self._build_speed_preview_controls(controls)
        speed_layout.addLayout(controls)
        self.trajectory_speed_changes = QLabel()
        self.trajectory_speed_changes.setWordWrap(True)
        speed_layout.addWidget(self.trajectory_speed_changes)
        self.trajectory_speed_panel.hide()
        layout.addWidget(self.trajectory_speed_panel)

    def _build_speed_anchor_controls(self, controls: QHBoxLayout) -> None:
        """Build anchor and equalization-range controls."""
        self.btn_set_trajectory_speed_anchor = declare_inspection(
            QPushButton("Set Start Anchor"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-set-trajectory-speed-anchor|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-set-trajectory-speed-anchor",
        )
        self.btn_set_trajectory_speed_anchor.setToolTip(
            "Keep this keyframe fixed as the start of a speed-equalization range."
        )
        self.btn_set_trajectory_speed_anchor.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_set_trajectory_speed_anchor.clicked.connect(
            self._request_selected_trajectory_speed_anchor
        )
        controls.addWidget(self.btn_set_trajectory_speed_anchor)
        self.btn_equalize_trajectory_speed = declare_inspection(
            QPushButton("Equalize Speed to Here"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-equalize-trajectory-speed|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-equalize-trajectory-speed",
        )
        self.btn_equalize_trajectory_speed.setToolTip(
            "Preview constant speed between the fixed start and this keyframe."
        )
        self.btn_equalize_trajectory_speed.setStyleSheet(
            StyleHelper.get_primary_button_style()
        )
        self.btn_equalize_trajectory_speed.clicked.connect(
            self._request_equalize_trajectory_speed_to_selected
        )
        controls.addWidget(self.btn_equalize_trajectory_speed)
        self.btn_make_intermediate_automatic = declare_inspection(
            QPushButton("Make Intermediate Automatic"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-make-intermediate-automatic|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-make-intermediate-automatic",
        )
        self.btn_make_intermediate_automatic.setToolTip(
            "Keep the timed endpoints and calculate every point between them."
        )
        self.btn_make_intermediate_automatic.clicked.connect(
            self._request_make_intermediate_automatic
        )
        controls.addWidget(self.btn_make_intermediate_automatic)
        self.btn_equalize_whole_trajectory = declare_inspection(
            QPushButton("Equalize Whole"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-equalize-whole-trajectory|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-anchor-controls-self-btn-equalize-whole-trajectory",
        )
        self.btn_equalize_whole_trajectory.setToolTip(
            "Preview constant speed between the trajectory endpoints."
        )
        self.btn_equalize_whole_trajectory.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_equalize_whole_trajectory.clicked.connect(
            self.trajectory_speed_equalize_whole_requested.emit
        )
        controls.addWidget(self.btn_equalize_whole_trajectory)

    def _build_speed_preview_controls(self, controls: QHBoxLayout) -> None:
        """Build controls for clearing, applying, or cancelling speed previews."""
        self.btn_clear_trajectory_speed_anchor = declare_inspection(
            QPushButton("Clear Anchor"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-clear-trajectory-speed-anchor|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-clear-trajectory-speed-anchor",
        )
        self.btn_clear_trajectory_speed_anchor.setToolTip(
            "Remove the selected speed start anchor without changing dates."
        )
        self.btn_clear_trajectory_speed_anchor.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_clear_trajectory_speed_anchor.clicked.connect(
            self.trajectory_speed_anchor_clear_requested.emit
        )
        controls.addWidget(self.btn_clear_trajectory_speed_anchor)
        self.btn_apply_speed_equalization = declare_inspection(
            QPushButton("Apply Equalization"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-apply-speed-equalization|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-apply-speed-equalization",
        )
        self.btn_apply_speed_equalization.setToolTip(
            "Keep these previewed dates in the working trajectory. "
            "Use trajectory Apply to save them."
        )
        self.btn_apply_speed_equalization.setStyleSheet(
            StyleHelper.get_primary_button_style()
        )
        self.btn_apply_speed_equalization.clicked.connect(
            self.trajectory_speed_equalization_apply_requested.emit
        )
        controls.addWidget(self.btn_apply_speed_equalization)
        self.btn_cancel_speed_equalization = declare_inspection(
            QPushButton("Cancel Equalization"),
            "src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-cancel-speed-equalization|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-speed-preview-controls-self-btn-cancel-speed-equalization",
        )
        self.btn_cancel_speed_equalization.setToolTip(
            "Restore the working dates from before this preview."
        )
        self.btn_cancel_speed_equalization.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        self.btn_cancel_speed_equalization.clicked.connect(
            self.trajectory_speed_equalization_cancel_requested.emit
        )
        controls.addWidget(self.btn_cancel_speed_equalization)

    def _build_map_management_controls(self) -> None:
        """Build map selection and lifecycle controls."""
        self.map_selector = declare_inspection(
            QComboBox(),
            "src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-map-selector|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-map-selector",
        )
        self.map_selector.setMinimumWidth(200)
        self.map_selector.setToolTip("Switch between maps in this world")
        self.map_selector.currentIndexChanged.connect(self._on_map_selected)
        self.toolbar.addWidget(self.map_selector)
        self.btn_new_map = declare_inspection(
            QPushButton("New Map"),
            "src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-btn-new-map|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-map-management-controls-self-btn-new-map",
        )
        self.btn_new_map.setToolTip("Create a new map in this world")
        self.btn_new_map.clicked.connect(self._on_create_map_clicked)
        self.toolbar.addWidget(self.btn_new_map)

    def _build_viewport_controls(self) -> None:
        """Build viewport fitting and settings controls."""
        self.btn_fit_view = declare_inspection(
            QPushButton("Fit to View"),
            "src-gui-widgets-map-widget-mapwidget-build-viewport-controls-self-btn-fit-view|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-viewport-controls-self-btn-fit-view",
        )
        self.btn_fit_view.setToolTip("Zoom and pan to fit all content in view")
        self.btn_fit_view.clicked.connect(self.view.fit_to_view)
        self.toolbar.addWidget(self.btn_fit_view)
        self.map_settings_menu = declare_inspection(
            QMenu(self),
            "src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-menu|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-menu",
        )
        self.map_settings_menu.setToolTipsVisible(True)
        self.map_settings_menu.aboutToShow.connect(self._populate_map_settings_menu)
        self.map_settings_action = declare_inspection(
            QAction("Map settings", self),
            "src-gui-widgets-map-widget-mapwidget-build-viewport-controls-self-btn-settings|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-build-viewport-controls-self-btn-settings",
        )
        self.map_settings_action.setToolTip(
            "Configure this map's scale, hierarchy and detail-map footprints"
        )
        self.map_settings_action.setMenu(self.map_settings_menu)
        self.toolbar.addAction(self.map_settings_action)
        self.btn_settings = cast(
            QToolButton, self.toolbar.widgetForAction(self.map_settings_action)
        )
        self.btn_settings.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.btn_settings.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _build_drawing_controls(self) -> None:
        """Build mutually exclusive marker and geometry drawing controls."""
        self.btn_add_marker = declare_inspection(
            QPushButton("Add Marker"),
            "src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-add-marker|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-add-marker",
        )
        self.btn_add_marker.setToolTip(
            "Add a marker to the map (click the map to choose its position)"
        )
        self.btn_add_marker.setCheckable(True)
        self.btn_add_marker.clicked.connect(self._on_add_marker_clicked)
        self.toolbar.addWidget(self.btn_add_marker)
        self.btn_draw_path = declare_inspection(
            QPushButton("Draw Path"),
            "src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-draw-path|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-draw-path",
        )
        self.btn_draw_path.setToolTip(
            "Draw a polyline path (click vertices, then Confirm or press Enter)"
        )
        self.btn_draw_path.setCheckable(True)
        self.btn_draw_path.clicked.connect(self._on_draw_path_clicked)
        self.toolbar.addWidget(self.btn_draw_path)
        self.btn_draw_region = declare_inspection(
            QPushButton("Draw Region"),
            "src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-draw-region|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-drawing-controls-self-btn-draw-region",
        )
        self.btn_draw_region.setToolTip(
            "Draw a polygon region (click vertices, then Confirm or press Enter)"
        )
        self.btn_draw_region.setCheckable(True)
        self.btn_draw_region.clicked.connect(self._on_draw_region_clicked)
        self.toolbar.addWidget(self.btn_draw_region)

    def _build_view_toggle_controls(self) -> None:
        """Build persistent map-view toggle controls."""
        self.btn_snap = declare_inspection(
            QPushButton("Snap"),
            "src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-snap|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-snap",
        )
        self.btn_snap.setToolTip("Toggle snapping to nearby feature vertices and edges")
        self.btn_snap.setCheckable(True)
        self.view.snapping_enabled = bool(
            self._map_view_settings.value(_SNAP_ENABLED_KEY, True, type=bool)
        )
        self.btn_snap.setChecked(self.view.snapping_enabled)
        self.btn_snap.clicked.connect(self._on_snap_toggled)
        self.toolbar.addWidget(self.btn_snap)
        self.btn_legend_toggle = declare_inspection(
            QPushButton("Legend"),
            "src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-legend-toggle|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-legend-toggle",
        )
        self.btn_legend_toggle.setToolTip("Show / hide the raster layer legend overlay")
        self.btn_legend_toggle.setCheckable(True)
        self.btn_legend_toggle.setChecked(False)
        self.btn_legend_toggle.toggled.connect(self._on_legend_toggle)
        self.toolbar.addWidget(self.btn_legend_toggle)
        self.btn_temporal_ghosts = declare_inspection(
            QPushButton("Temporal Ghosts"),
            "src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-temporal-ghosts|map.visibility|help-inspect-src-gui-widgets-map-widget-mapwidget-build-view-toggle-controls-self-btn-temporal-ghosts",
        )
        self.btn_temporal_ghosts.setCheckable(True)
        self.btn_temporal_ghosts.setChecked(False)
        self.btn_temporal_ghosts.setToolTip(
            "Show selectable authoring ghosts for vector features outside "
            "the current playhead date"
        )
        self.btn_temporal_ghosts.toggled.connect(self.view.set_temporal_ghosts_visible)
        self.toolbar.addWidget(self.btn_temporal_ghosts)

    def _build_mode_controls(self) -> None:
        """Build trajectory-edit access and the active-mode indicator."""
        self.btn_edit_trajectory = declare_inspection(
            QPushButton("Edit Trajectory"),
            "src-gui-widgets-map-widget-mapwidget-build-mode-controls-self-btn-edit-trajectory|map.trajectories|help-inspect-src-gui-widgets-map-widget-mapwidget-build-mode-controls-self-btn-edit-trajectory",
        )
        self.btn_edit_trajectory.setToolTip(
            "Edit this entity's trajectory directly on the map"
        )
        self.btn_edit_trajectory.clicked.connect(self._request_selected_trajectory_edit)
        self._edit_trajectory_action = self.toolbar.addWidget(self.btn_edit_trajectory)
        self._edit_trajectory_action.setEnabled(False)
        self._edit_trajectory_action.setVisible(False)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(spacer)
        self.mode_indicator = declare_inspection(
            QPushButton("● Normal"),
            "src-gui-widgets-map-widget-mapwidget-build-mode-controls-self-mode-indicator|map.features|help-inspect-src-gui-widgets-map-widget-mapwidget-build-mode-controls-self-mode-indicator",
        )
        self.mode_indicator.setToolTip("Current editing mode — click to exit")
        self.mode_indicator.clicked.connect(self._on_mode_indicator_clicked)
        self._mode_indicator_mode = "normal"
        self._apply_mode_indicator_style("normal")
        self.toolbar.addWidget(self.mode_indicator)

    def _connect_view_signals(self) -> None:
        """Wire map-view interactions to widget handlers and public signals."""
        self.view.marker_moved.connect(self._on_marker_moved)
        self.view.marker_clicked.connect(self.marker_clicked.emit)
        self.view.marker_clicked.connect(self._on_marker_clicked_internal)
        self.view.trajectory_edit_requested.connect(self.trajectory_edit_requested.emit)
        self.view.trajectory_keyframe_selected.connect(
            self.trajectory_keyframe_selected.emit
        )
        self.view.trajectory_keyframe_moved.connect(self.trajectory_keyframe_moved.emit)
        self.view.trajectory_midpoint_insert_requested.connect(
            self.trajectory_midpoint_insert_requested.emit
        )
        self.view.trajectory_second_destination_moved.connect(
            self.trajectory_second_destination_moved.emit
        )
        self.view.trajectory_second_destination_placed.connect(
            self.trajectory_second_destination_placed.emit
        )
        self.view.trajectory_delete_selected_requested.connect(
            self._request_trajectory_keyframe_deletion
        )
        self.view.add_marker_requested.connect(self._on_create_marker_requested)
        self.view.marker_placement_ended.connect(self._on_marker_placement_ended)
        self.view.delete_marker_requested.connect(self._on_delete_marker_requested)
        self.view.change_marker_color_requested.connect(
            self.change_marker_color_requested.emit
        )
        self.view.marker_visual_style_changed.connect(
            self.marker_visual_style_changed.emit
        )
        self.view.marker_appearance_changed.connect(self.marker_appearance_changed.emit)
        self.view.marker_drop_requested.connect(self.marker_drop_requested.emit)
        self.view.mouse_coordinates_changed.connect(self._on_mouse_coordinates_changed)
        self.view.zoom_factor_changed.connect(self._on_zoom_factor_changed)
        self.view.viewport_resized.connect(lambda _: self._position_legend_overlay())
        self.setFocusProxy(self.view)
        self.view.drawing_finished.connect(self._on_drawing_finished)
        self.view.drawing_cancelled.connect(self._on_drawing_cancelled)
        self.view.feature_style_changed.connect(self.feature_style_changed.emit)
        self.view.feature_geometry_changed.connect(self.feature_geometry_changed.emit)
        # Strips above the map resize it without resizing this widget.
        self.view.viewport_resized.connect(
            lambda _event: self._update_map_edit_action_position()
        )
        self.view.feature_base_geometry_edit_requested.connect(
            self.feature_base_geometry_edit_requested.emit
        )
        self.view.feature_geometry_edit_requested.connect(
            self.feature_geometry_edit_requested.emit
        )
        self.view.feature_geometry_manage_requested.connect(
            self.feature_geometry_manage_requested.emit
        )
        self.view.feature_geometry_cancel_requested.connect(
            self.feature_geometry_cancel_requested.emit
        )
        self.view.temporal_validity_requested.connect(
            self.layer_panel.edit_temporal_validity
        )
        self.view.temporal_jump_requested.connect(self.layer_panel.jump_to_valid_time)
        self.view.temporal_show_in_layers_requested.connect(
            self.layer_panel.select_node
        )
        self.view.effective_visibility_changed.connect(
            self._refresh_selected_trajectory_visibility
        )
        self.view.effective_visibility_changed.connect(self._update_inspector_action)
        self.view.feature_geometry_changed.connect(self._on_geometry_changed)
        self.view.graphics_scene.selectionChanged.connect(self._on_selection_changed)
        self.view.marker_clicked.connect(self._on_marker_clicked_select_layer)

    def _connect_layer_panel_signals(self) -> None:
        """Wire layer-panel actions to map operations and public signals."""
        self._layer_navigation_focus = LayerNavigationFocus(
            self.view, self.layer_panel.tree_view
        )
        self.layer_panel.layer_selected.connect(self._on_layer_panel_selected)
        self.layer_panel.create_group_requested.connect(self._on_create_group)
        self.layer_panel.create_layer_requested.connect(self._on_create_layer)
        self.layer_panel.delete_layer_requested.connect(self._on_delete_layer)
        self.layer_panel.layer_renamed.connect(self._on_layer_renamed)
        self.layer_panel.layer_opacity_changed.connect(self._on_layer_opacity_changed)
        self.layer_panel.layer_properties_changed.connect(
            self.layer_properties_changed.emit
        )
        self.layer_panel.create_raster_layer_requested.connect(
            self._on_create_raster_layer
        )
        self.layer_panel.raster_edit_requested.connect(self._on_raster_edit_requested)
        self.layer_panel.raster_edit_stopped.connect(self._on_raster_edit_stopped)
        self.layer_panel.raster_palette_edit_requested.connect(
            self.raster_palette_edit_requested.emit
        )
        self.layer_panel.raster_settings_changed.connect(
            self._on_raster_settings_changed
        )
        self.layer_panel.raster_layer_selected.connect(self._on_raster_layer_selected)
        self.layer_panel.raster_snapshot_selected.connect(
            self._on_raster_snapshot_selected
        )
        self.layer_panel.temporal_jump_requested.connect(
            self.jump_to_time_requested.emit
        )
        self.layer_panel.temporal_counts_changed.connect(
            self._on_temporal_counts_changed
        )
        self.layer_panel.temporal_filter_changed.connect(
            self._on_temporal_filter_changed
        )

    def _connect_raster_signals(self) -> None:
        """Forward raster-edit signals between the view and layer panel."""
        self.view.raster_stroke_completed.connect(self.raster_stroke_completed.emit)
        self.view.raster_value_probed.connect(self.raster_value_probed.emit)
        self.view.raster_edit_externally_stopped.connect(
            self.layer_panel.reset_edit_toggle
        )
        self.view.raster_edit_externally_stopped.connect(self._on_raster_edit_stopped)
        self.view.raster_brush_resize_requested.connect(
            self._on_raster_brush_resize_from_view
        )
        self.view.raster_tool_shortcut_requested.connect(
            self.layer_panel.set_raster_tool_mode
        )

    @Slot(int, int)
    def _on_temporal_counts_changed(self, _valid: int, outside: int) -> None:
        """Refresh the compact map-level temporal awareness control."""
        noun = "feature" if outside == 1 else "features"
        self.temporal_outside_button.setText(f"{outside} {noun} outside this date")
        self.temporal_outside_button.setVisible(outside > 0)
        if outside == 0 and self.temporal_outside_button.isChecked():
            self.temporal_outside_button.setChecked(False)

    @Slot(bool)
    def _on_temporal_filter_changed(self, enabled: bool) -> None:
        """Keep map-level and layer-panel temporal filters synchronized."""
        self.temporal_outside_button.blockSignals(True)
        self.temporal_outside_button.setChecked(enabled)
        self.temporal_outside_button.blockSignals(False)

    def minimumSizeHint(self) -> QSize:
        """Allow the widget to shrink inside its dock.

        Returns:
            QSize: Minimum usable size for the map widget.
        """
        return QSize(200, 150)

    def sizeHint(self) -> QSize:
        """Preferred size for the map widget.

        Returns:
            QSize: Comfortable working size for map interaction.
        """
        return QSize(600, 400)

    def _position_legend_overlay(self) -> None:
        """Position the legend overlay fully within the map view viewport.

        Always anchors to the top-left corner so long class lists expand
        downward and are never clipped.  Width is capped at 360 px and height
        is capped to the available viewport height so the overlay never
        extends outside the map area.
        """
        _MARGIN = 12
        legend = self.legend_overlay
        vp_rect = self.view.viewport().geometry()

        available_w = vp_rect.width() - 2 * _MARGIN
        available_h = vp_rect.height() - 2 * _MARGIN

        if available_w <= 0 or available_h <= 0:
            return

        # Force layout recalculation so sizeHint() reflects current content.
        # Without this, sizeHint() is stale on the first show after set_layer()
        # adds new widgets, causing the overlay to render too small until the
        # next event-loop pass.
        outer_layout = legend.layout()
        if outer_layout is not None:
            outer_layout.activate()
        content_layout = legend._content.layout()
        if content_layout is not None:
            content_layout.activate()

        max_w = min(360, available_w)
        legend.setMaximumWidth(max_w)
        legend.setMaximumHeight(available_h)

        header_h = legend._header_label.sizeHint().height() + 10
        title_h = (
            legend._title_label.sizeHint().height()
            if legend._title_label.isVisible()
            else 0
        )
        w = max_w

        # Compute ideal height from content widget so every row is shown.
        # Include the title label (in outer layout, not inside _content).
        content_h = legend._content.sizeHint().height()
        ideal_h = content_h + header_h + title_h + 16  # padding
        h = min(ideal_h, available_h)

        # Anchor to top-left of the viewport.
        x = vp_rect.x() + _MARGIN
        y = vp_rect.y() + _MARGIN
        legend.move(x, y)
        legend.raise_()  # Ensure it floats above the QGraphicsView viewport
        legend.resize(w, h)

    @Slot(object, object)
    def _on_raster_layer_selected(self, node_id: object, layer_meta: object) -> None:
        """Show/hide and populate the floating legend overlay.

        Connected to :attr:`MapLayerPanel.raster_layer_selected`.  When
        *node_id* is ``None`` the overlay is hidden; otherwise it is updated
        with *layer_meta* and shown.

        Args:
            node_id: The selected raster layer's ID, or ``None``.
            layer_meta: The raster layer metadata dict, or ``None``.
        """
        overlay = self.legend_overlay
        # Notify the edit tool so SAMPLE can probe without requiring edit mode.
        if hasattr(self.view, "_raster_edit_tool"):
            self.view._raster_edit_tool.set_preview_node_id(
                str(node_id) if node_id else None
            )
        if not node_id or not isinstance(layer_meta, dict) or not layer_meta:
            overlay.hide()
            self.btn_legend_toggle.blockSignals(True)
            self.btn_legend_toggle.setChecked(False)
            self.btn_legend_toggle.blockSignals(False)
        else:
            name_map = {}
            for e in self._cached_entities:
                if getattr(e, "id", None) and getattr(e, "name", None):
                    name_map[e.id] = e.name
            for ev in self._cached_events:
                if getattr(ev, "id", None) and getattr(ev, "name", None):
                    name_map[ev.id] = ev.name

            overlay.set_layer(layer_meta, name_map=name_map)
            # Do NOT auto-show or force the toggle — the user controls
            # legend visibility via btn_legend_toggle.  Just reposition if
            # the overlay is already visible so new content fits correctly.
            if overlay.isVisible():
                self._position_legend_overlay()
                QTimer.singleShot(0, self._position_legend_overlay)

    @Slot(int)
    def _on_raster_brush_resize_from_view(self, new_size: int) -> None:
        """Sync panel brush-size spinbox when Ctrl+scroll resized the brush."""
        self.layer_panel.set_raster_brush_size(new_size)

    @Slot(bool)
    def _on_legend_toggle(self, checked: bool) -> None:
        """Show or hide the legend overlay from the toolbar button.

        Args:
            checked: ``True`` to show; ``False`` to hide.
        """
        if checked:
            # Position BEFORE show() so the first paint is at the correct
            # size.  _position_legend_overlay activates layouts and reads
            # sizeHints from the toggle-button checked state (not isVisible),
            # so it works correctly while the overlay is still hidden.
            self._position_legend_overlay()
            self.legend_overlay.show()
        else:
            self.legend_overlay.hide()

    @Slot(str, float)
    def _on_raster_snapshot_selected(self, _node_id: str, lore_date: float) -> None:
        """Forward snapshot selection to timeline playhead jump."""
        self.jump_to_time_requested.emit(lore_date)

    def _on_selection_changed(self) -> None:
        """Updates UI state based on selection."""
        self._update_inspector_action()
        self._update_trajectory_edit_action()

    def _request_selected_trajectory_edit(self) -> None:
        """Request editing for the currently selected trajectory owner."""
        target = self.feature_actions.target
        if target is not None:
            guard = self.feature_actions.capture_guard(target.object_id, "journey")
            self.feature_actions.activate(target, "journey", guard)

    def _request_selected_trajectory_date_edit(self) -> None:
        """Request temporal editing for the selected stable keyframe."""
        selected_id = self.view.trajectory_edit_overlay.selected_keyframe_id
        if selected_id is not None:
            self.trajectory_date_edit_requested.emit(selected_id)

    def _on_trajectory_arrival_mode_changed(self, index: int) -> None:
        """Forward a user-selected arrival mode."""
        mode = self.trajectory_arrival_mode.itemData(index)
        if isinstance(mode, str):
            self.trajectory_arrival_mode_changed.emit(mode)

    def _request_selected_trajectory_speed_anchor(self) -> None:
        """Request the selected keyframe as the speed start anchor."""
        selected_id = self.view.trajectory_edit_overlay.selected_keyframe_id
        if selected_id is not None:
            self.trajectory_speed_anchor_requested.emit(selected_id)

    def _request_equalize_trajectory_speed_to_selected(self) -> None:
        """Request equalization from the anchor to the selected keyframe."""
        selected_id = self.view.trajectory_edit_overlay.selected_keyframe_id
        if selected_id is not None:
            self.trajectory_speed_equalize_requested.emit(selected_id)

    def _request_make_intermediate_automatic(self) -> None:
        """Request automatic timing between the range anchor and selection."""
        selected_id = self.view.trajectory_edit_overlay.selected_keyframe_id
        if selected_id is not None:
            self.trajectory_make_intermediate_automatic_requested.emit(selected_id)

    def _update_trajectory_edit_action(self) -> None:
        """Expose direct editing only for a selected entity trajectory."""
        target = self.feature_actions.target
        context = self.feature_actions.context()
        item = self.view.find_item_by_id(target.object_id) if target else None
        selected_marker = item if isinstance(item, MarkerItem) else None
        is_event = (
            selected_marker is not None and selected_marker.object_type == "event"
        )
        can_record = (
            selected_marker is not None
            and not is_event
            and context is not None
            and not context.locked
            and not context.outside_date
            and context.canvas_available
        )

        can_edit = (
            can_record
            and selected_marker is not None
            and self._trajectory_edit_marker_id is None
        )
        if selected_marker is not None:
            has_trajectory = selected_marker.marker_id in self._active_trajectories
            self.btn_edit_trajectory.setText(
                "Edit Trajectory" if has_trajectory else "Create Trajectory"
            )
        self._edit_trajectory_action.setVisible(can_edit)
        self._edit_trajectory_action.setEnabled(can_edit)
        self.feature_actions.refresh()

    # -- Trajectory / drawing / dialog methods provided by mixins ------

    @Slot()
    def _populate_map_settings_menu(self) -> None:
        """Refresh grouped map settings while retaining existing action handlers."""
        menu = self.map_settings_menu
        menu.clear()
        add_menu_section(menu, "Scale")
        scale_action = declare_inspection(
            menu.addAction("Scale and distance calibration…"),
            "map.settings.scale|map.calibration|help-inspect-map-settings-scale",
        )
        scale_action.triggered.connect(self._configure_map_width)
        add_menu_section(menu, "Map hierarchy")
        active_map = next(
            (m for m in self.maps_data if m.id == self.get_selected_map_id()), None
        )
        has_parent = bool(
            active_map and (active_map.attributes or {}).get("parent_map_id")
        )
        manage_action = declare_inspection(
            menu.addAction("Manage Map Hierarchy…"),
            "src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-master-action|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-master-action",
        )
        manage_action.triggered.connect(self._on_manage_hierarchy_clicked)
        independent_action = declare_inspection(
            menu.addAction("Make independent"),
            "map.hierarchy.independent|map.settings|help-inspect-map-hierarchy-independent",
        )
        independent_action.setEnabled(has_parent)
        independent_action.triggered.connect(
            lambda: self.make_map_independent_requested.emit(self.get_selected_map_id())
        )

        register_action = declare_inspection(
            menu.addAction("Attach or change parent…"),
            "src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-register-action|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-register-action",
        )
        register_action.setEnabled(active_map is not None and len(self.maps_data) > 1)
        register_action.triggered.connect(self._on_register_detail_map_clicked)

        add_menu_section(menu, "Detail-map footprints")
        show_footprints_action = declare_inspection(
            menu.addAction("Show Footprints"),
            "src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-show-footprints-action|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-show-footprints-action",
        )
        show_footprints_action.setCheckable(True)
        show_footprints_action.setChecked(self.view.footprints_visible)

        def _on_show_footprints_toggled(checked: bool) -> None:
            self._map_view_settings.setValue(_SHOW_FOOTPRINTS_KEY, checked)
            self.view.set_footprints_visible(checked)
            self._update_mode_indicator()

        show_footprints_action.toggled.connect(_on_show_footprints_toggled)

        edit_footprint_action = declare_inspection(
            menu.addAction("Edit Footprint…"),
            "src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-edit-footprint-action|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-edit-footprint-action",
        )
        edit_footprint_action.setEnabled(
            self.view.footprints_visible
            and (bool(self.view.footprint_names()) or has_parent)
        )
        if not edit_footprint_action.isEnabled():
            edit_footprint_action.setToolTip(
                "Show footprints before editing their placement."
                if not self.view.footprints_visible
                else "Open a detail map or a map containing detail-map footprints."
            )
        edit_footprint_action.triggered.connect(self._on_edit_footprint_clicked)

        menu.addSeparator()
        delete_action = declare_inspection(
            menu.addAction("Delete map…"),
            "src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-delete-action|map.settings|help-inspect-src-gui-widgets-map-widget-mapwidget-show-map-overflow-menu-delete-action",
        )
        delete_action.triggered.connect(self._on_delete_map_clicked)

    @Slot()
    def _on_mode_indicator_clicked(self) -> None:
        """Cancel the current map edit when the active-mode pill is clicked."""
        if not self.cancel_map_subtool():
            self.cancel_active_session()

    @Slot()
    def _on_add_marker_clicked(self) -> None:
        """Toggle marker preview placement mode."""
        if self.active_map_session_mode() == "marker":
            self.cancel_active_session()
            return
        self.request_edit_transition("place a marker", self._begin_marker_placement)

    def _begin_marker_placement(self) -> None:
        self.cancel_active_session()
        self.btn_draw_path.setChecked(False)
        self.btn_draw_region.setChecked(False)
        self.view.start_marker_placement()
        self._update_mode_indicator()

    @Slot()
    def _on_marker_placement_ended(self) -> None:
        """Reset toolbar state after marker placement or cancellation."""
        self.btn_add_marker.setChecked(False)
        self._update_mode_indicator()

    @Slot()
    def _on_snap_toggled(self) -> None:
        """Toggles snapping on the map view."""
        enabled = self.btn_snap.isChecked()
        self._map_view_settings.setValue(_SNAP_ENABLED_KEY, enabled)
        self.view.snapping_enabled = enabled

    @Slot()
    def active_map_session_mode(self) -> str | None:
        """Return the active map authoring/editing session identifier."""
        neighbor = getattr(self, "neighbor_region_controls", None)
        if neighbor is not None and neighbor.active:
            return "neighbor_region"
        if self.view.is_placing_marker:
            return "marker"
        if self.view.is_drawing:
            return self.view.drawing_mode
        if self.view.is_editing_vertices:
            return "vertices"
        if self.view.is_editing_marker_appearance:
            return "marker_appearance"
        if self.view.is_editing_footprint:
            return "footprint"
        return None

    def is_active_map_session_valid(self) -> bool:
        """Return whether the active map session can currently be confirmed."""
        mode = self.active_map_session_mode()
        if mode == "neighbor_region":
            controls = self.neighbor_region_controls
            return (
                controls.stage == "accepted"
                or controls.ready
                or (controls.stage == "drawing" and self.view._drawing_tool.can_finish)
            )
        if mode == "marker":
            return self.view.has_marker_placement_preview
        if mode in {"path", "region"}:
            return self.view._drawing_tool.can_finish
        if mode == "vertices":
            return (
                not self._feature_geometry_edit_pending
                and self._feature_geometry_apply_available
                and not self._feature_geometry_draft_error
                and not self.region_edit_tools.active
            )
        return mode == "marker_appearance" or (
            mode == "footprint" and not self.view.footprint_edit_conflicted
        )

    @Slot()
    def confirm_active_session(self) -> None:
        """Confirm the active step or save the parent geometry session."""
        if self.region_edit_tools.confirm_step():
            return
        if self.view._drawing_tool.trace.active:
            self.view._drawing_tool.accept_trace()
            return
        if self.neighbor_region_controls.active:
            self.neighbor_region_controls.confirm_step()
            return
        if not self.is_active_map_session_valid():
            return
        mode = self.active_map_session_mode()
        if mode == "marker":
            self.view.confirm_marker_placement()
        elif mode in {"path", "region"}:
            self.view.finish_drawing()
        elif mode == "vertices":
            if self.view._vertex_editor.is_managed_session:
                self.feature_geometry_apply_requested.emit()
            else:
                self.view.finish_editing()
        elif mode == "marker_appearance":
            self.view.finish_marker_appearance_edit()
        elif mode == "footprint":
            self.view.finish_footprint_edit()
        self._update_mode_indicator()

    def cancel_map_subtool(self) -> bool:
        """Cancel an in-progress cut, new part or trace before its parent edit."""
        if self.region_edit_tools.close_step():
            return True
        trace = self.view._drawing_tool.trace
        if trace.active:
            trace.cancel()
            return True
        if self.neighbor_region_controls.stage in {"preview", "accepted"}:
            self.neighbor_region_controls.back_requested.emit()
            return True
        return False

    @Slot()
    def cancel_active_session(self) -> None:
        """Discard the active map session without persisting its working copy."""
        if self._feature_geometry_edit_pending:
            return
        self.region_edit_tools.close_step()
        mode = self.active_map_session_mode()
        if mode == "neighbor_region":
            self.neighbor_region_controls.cancel_requested.emit()
            return
        if mode == "marker":
            self.view.cancel_marker_placement()
        elif mode in {"path", "region"}:
            self.view.cancel_drawing()
        elif mode == "vertices":
            if self.view._vertex_editor.is_managed_session:
                self.feature_geometry_cancel_requested.emit()
            else:
                self.view._vertex_editor.cancel_vertex_editing()
        elif mode == "marker_appearance":
            self.view.cancel_marker_appearance_edit()
        elif mode == "footprint":
            self.view.cancel_footprint_edit()
        self._update_mode_indicator()

    @Slot(str, object)
    def _on_geometry_changed(self, marker_id: str, geometry: Geometry) -> None:
        """Refreshes mode indicator when vertex editing completes.

        Args:
            marker_id: The feature whose geometry changed.
            geometry: The updated geometry list.

        """
        self._update_mode_indicator()

    # -- Trajectory position / time methods provided by MapTrajectoryMixin --

    def set_maps(self, maps: list) -> None:
        """Populates the map selector with available maps.

        Args:
            maps: List of Map objects.

        """
        self.map_selector.blockSignals(True)
        self.map_selector.clear()
        self._maps_data = maps
        if self._accepted_map_id and not any(
            map_data.id == self._accepted_map_id for map_data in maps
        ):
            self._accepted_map_id = None
            self.feature_actions.reset()

        for m in maps:
            self.map_selector.addItem(m.name, m.id)

        self.map_selector.setCurrentIndex(
            self.map_selector.findData(self._accepted_map_id)
        )
        self.map_selector.blockSignals(False)

        if not maps:
            self._splitter.hide()
            self.toolbar.hide()
            self.empty_state.show()
        else:
            self.empty_state.hide()
            self.toolbar.show()
            self._splitter.show()

    def select_map(self, map_id: str) -> None:
        """Selects the map with the given ID in the dropdown."""
        index = self.map_selector.findData(map_id)
        if index >= 0:
            logger.debug(f"Selecting map index {index} for id {map_id}")
            self.map_selector.setCurrentIndex(index)
        else:
            logger.warning(f"Map ID {map_id} not found in selector")

    def set_breadcrumb(self, chain: list) -> None:
        """Update the breadcrumb label from the nesting ancestor chain.

        Args:
            chain: Ordered list of ``(map_id, map_name)`` tuples from root
                to the current map.  An empty list hides the breadcrumb.

        """
        if len(chain) <= 1:
            self.breadcrumb_label.hide()
            self.btn_parent.hide()
            self._breadcrumb_row.hide()
            self._breadcrumb_parent_id = None
            return

        theme = ThemeManager().get_theme()
        link_color = theme["link_neutral"]
        dim_color = theme["supporting_caption"]

        parts = []
        for i, (mid, mname) in enumerate(chain):
            mid, mname = escape(mid, quote=True), escape(mname)
            is_last = i == len(chain) - 1
            if is_last:
                parts.append(f'<span style="color:{dim_color};">{mname}</span>')
            else:
                parts.append(
                    f'<a href="{mid}" style="color:{link_color};'
                    f' text-decoration:underline;">{mname}</a>'
                )

        separator = f' <span style="color:{dim_color};">›</span> '
        self.breadcrumb_label.setText(separator.join(parts))
        self.breadcrumb_label.show()

        # Back-to-parent: parent is the second-to-last in the chain.
        parent_id = (
            chain[-2][0] if len(chain) >= _MINIMUM_BREADCRUMB_CHAIN_LENGTH else None
        )
        self._breadcrumb_parent_id = parent_id
        self.btn_parent.setVisible(parent_id is not None)
        self._breadcrumb_row.show()

    @Slot()
    def _on_navigate_to_parent(self) -> None:
        """Navigate to the parent map when the back button is clicked."""
        if self._breadcrumb_parent_id:
            self.select_map(self._breadcrumb_parent_id)

    def request_edit_transition(
        self, reason: str, continuation: Callable[[], None]
    ) -> None:
        """Send replacement intent to the app guard when composed."""
        if self.edit_transition_handler is not None:
            self.edit_transition_handler(reason, continuation)
        else:
            continuation()

    @Slot(int)
    def _on_map_selected(self, index: int) -> None:
        """Request navigation while retaining the accepted authoring context."""
        map_id = self.map_selector.itemData(index) if index >= 0 else None
        if map_id == self._accepted_map_id:
            return
        self.map_selector.blockSignals(True)
        self.map_selector.setCurrentIndex(
            self.map_selector.findData(self._accepted_map_id)
        )
        self.map_selector.blockSignals(False)
        if map_id is not None:
            self.map_selection_requested.emit(map_id)
            self.request_edit_transition(
                "open another map", lambda: self.accept_map_selection(map_id)
            )

    def accept_map_selection(self, map_id: str) -> None:
        """Commit a still-available selection after approval."""
        index = self.map_selector.findData(map_id)
        if index < 0 or map_id == self._accepted_map_id:
            return
        self.layer_panel.close_properties_editor()
        self.cancel_active_session()
        self._accepted_map_id = map_id
        self.feature_actions.reset(
            wait_for_scene=bool(self.view.markers or self.view.feature_items)
        )
        self.map_selector.blockSignals(True)
        self.map_selector.setCurrentIndex(index)
        self.map_selector.blockSignals(False)
        self.map_selected.emit(map_id)

    def get_selected_map_id(self) -> Optional[str]:
        """Return the accepted map while navigation awaits a decision."""
        return self._accepted_map_id

    @property
    def maps_data(self) -> list:
        """The currently loaded list of :class:`Map` objects."""
        return self._maps_data

    @Slot(str, float, float)
    def _on_marker_moved(self, marker_id: str, x: float, y: float) -> None:
        """Handles marker movement from the view.

        Updates the widget's marker position and emits signal for persistence.

        Args:
            marker_id: ID of the moved marker.
            x: New normalized X coordinate.
            y: New normalized Y coordinate.

        """
        # A trajectory owns its marker from the first dated location onward.
        if (
            marker_id in self._active_trajectories
            and not self._can_move_trajectory_marker(marker_id)
        ):
            self._update_trajectory_positions()
            logger.warning(
                "Ignored direct movement of trajectory marker %s; "
                "the trajectory owns it at the current playhead time.",
                marker_id,
            )
            return

        # No active trajectory yet: update the ordinary marker position and persist.
        self._base_marker_positions[marker_id] = (x, y)
        self.update_marker_position(marker_id, x, y)

        # Emit signal so app layer can persist the change
        self.marker_position_changed.emit(marker_id, x, y)

        logger.debug(f"MapWidget: marker {marker_id} moved to ({x:.3f}, {y:.3f})")

    @Slot(float, float, bool)
    def _on_mouse_coordinates_changed(
        self, x: float, y: float, in_bounds: bool
    ) -> None:
        """Updates the coordinate label.

        Args:
            x: Normalized X [0-1]
            y: Normalized Y [0-1]
            in_bounds: True if cursor is over the map image.

        """
        if not in_bounds:
            self.coord_label.setText("Ready")
            return

        # 1. Format Normalized
        norm_str = f"N: ({x:.4f}, {y:.4f})"

        # 2. Format Real World (KM)
        width_meters = self.view.map_width_meters

        # Calculate Aspect Ratio to find Height
        # Prefer the underlying map image bounds so that Y scaling
        # is tied to the actual map, not to dynamic scene extents.
        height_meters = width_meters  # Default fallback: square
        aspect_ratio = None

        pixmap_item = getattr(self.view, "pixmap_item", None)
        if pixmap_item is not None:
            img_rect = pixmap_item.boundingRect()
            if img_rect.width() > 0 and img_rect.height() > 0:
                aspect_ratio = img_rect.width() / img_rect.height()
        else:
            # Fallback: use sceneRect for aspect ratio if no pixmap is available
            scene_rect = self.view.sceneRect()
            if scene_rect.width() > 0 and scene_rect.height() > 0:
                aspect_ratio = scene_rect.width() / scene_rect.height()

        if aspect_ratio:
            height_meters = width_meters / aspect_ratio

        km_x = (x * width_meters) / 1000.0
        km_y = (y * height_meters) / 1000.0

        km_str = f"RW: {km_x:.2f} km, {km_y:.2f} km"

        new_text = f"{norm_str} | {km_str}"

        # Only update if text changed
        if self.coord_label.text() != new_text:
            self.coord_label.setText(new_text)
            # logger.debug(f"Coords updated: {new_text} | Label Width Hint: {self.coord_label.sizeHint().width()}")

    @Slot(float)
    def _on_zoom_factor_changed(self, factor: float) -> None:
        """Update the map status row with zoom relative to Fit to View."""
        self.zoom_label.setText(f"Zoom: {factor:.2f}×")

    def load_map(self, image_path: str) -> bool:
        """Loads a map image.

        Args:
            image_path: Path to the image file.

        Returns:
            bool: True if successful, False otherwise.

        """
        ok = self.view.load_map(image_path)
        if ok:
            # A fresh pixmap item was just created — re-apply the
            # basemap layer node's visibility/opacity to it.
            self._sync_basemap_to_view()
        return ok

    # -- Layer management provided by MapLayerMixin --------------------

    # ------------------------------------------------------------------
    # Marker CRUD (with layer integration)
    # ------------------------------------------------------------------

    def add_marker(
        self,
        marker_id: str,
        object_type: str,
        label: str,
        x: float,
        y: float,
        color: Optional[str] = None,
        description: Optional[str] = None,
        lore_date: Optional[float] = None,
        feature_type: str = "point",
        geometry: Geometry | None = None,
        style: Optional[dict] = None,
        visual_attributes: Optional[dict] = None,
    ) -> None:
        """Adds a marker or feature to the map.

        Also auto-registers a corresponding layer node (HIGH-6).

        Args:
            marker_id: Unique identifier for the marker.
            object_type: Type of object ('entity' or 'event').
            label: Marker label text.
            x: Normalized X coordinate [0.0, 1.0].
            y: Normalized Y coordinate [0.0, 1.0].
            color: Optional color hex string.
            description: Optional description for tooltip.
            lore_date: Optional lore timestamp for temporal filtering.
            feature_type: 'point', 'path', or 'region'.
            geometry: Optional list of coordinate dicts for paths/regions.
            style: Optional visual override dict.
            visual_attributes: Optional dict with ``_v_*`` visual override keys.

        """
        self.view.add_marker(
            marker_id,
            object_type,
            label,
            x,
            y,
            color,
            description,
            lore_date,
            feature_type,
            geometry,
            style,
            visual_attributes,
        )
        self._base_marker_positions[marker_id] = (x, y)
        # Auto-register in layer hierarchy
        self._register_layer_node(marker_id, label, feature_type)

    def update_marker_position(self, marker_id: str, x: float, y: float) -> None:
        """Updates a marker's position.

        Args:
            marker_id: Unique identifier for the marker.
            x: Normalized X coordinate.
            y: Normalized Y coordinate.

        """
        self.view.update_marker_position(marker_id, x, y)

    def update_feature_geometry(
        self,
        marker_id: str,
        geometry: Geometry,
        anchor_x: float,
        anchor_y: float,
    ) -> None:
        """Replace the rendered geometry for one path or region."""
        self.view.update_feature_geometry(marker_id, geometry, anchor_x, anchor_y)

    def show_feature_geometry_edit(self, label: str, source: str) -> None:
        """Show the working-copy controls for a feature geometry edit."""
        self.feature_geometry_edit_label.setText(label)
        self.feature_geometry_edit_source.setText(source)
        self.feature_geometry_edit_strip.show()
        self.geometry_draft_feedback.hide()
        self._feature_geometry_draft_error = ""
        self._feature_geometry_edit_pending = False
        self.region_edit_tools.setEnabled(True)
        self._update_mode_indicator()

    def set_feature_geometry_edit_pending(self, pending: bool) -> None:
        """Disable shared edit actions while a geometry command is running."""
        self._feature_geometry_edit_pending = pending
        self.region_edit_tools.setEnabled(not pending)
        self._update_mode_indicator()

    def set_feature_geometry_edit_available(
        self, available: bool, explanation: str = ""
    ) -> None:
        """Render validation/conflict state supplied by the session owner."""
        self._feature_geometry_apply_available = available
        self.btn_geometry_discard_reload.setVisible(not available)
        self.btn_geometry_discard_reload.setEnabled(
            not self._feature_geometry_edit_pending
        )
        self.btn_confirm_map_edit.setToolTip(
            explanation or self._feature_geometry_draft_error
        )
        self._update_mode_indicator()

    def set_feature_geometry_draft_error(self, explanation: str) -> None:
        """Disable Apply for an invalid draft while keeping its handles editable."""
        if explanation == self._feature_geometry_draft_error:
            return
        self._feature_geometry_draft_error = explanation
        self.geometry_draft_feedback.setText(explanation)
        self.geometry_draft_feedback.setVisible(bool(explanation))
        if self._feature_geometry_apply_available:
            self.btn_confirm_map_edit.setToolTip(explanation)
        self._update_mode_indicator()

    def hide_feature_geometry_edit(self) -> None:
        """Hide working-copy controls after apply or cancellation."""
        self.region_edit_tools.set_target(None)
        self.feature_geometry_edit_strip.hide()
        self._feature_geometry_apply_available = True
        self._feature_geometry_draft_error = ""
        self.btn_geometry_discard_reload.hide()
        self._feature_geometry_edit_pending = False
        self._update_mode_indicator()

    def remove_marker(self, marker_id: str) -> None:
        """Removes a marker from the map and its layer node (MEDIUM-7).

        Args:
            marker_id: ID of the marker to remove.

        """
        self._unregister_layer_node(marker_id)
        self.view.remove_marker(marker_id)
        self._base_marker_positions.pop(marker_id, None)

    def exit_editing_modes(self) -> None:
        """Exit active map and layer editing modes without committing edits."""
        self.cancel_active_session()
        if self.view._raster_edit_tool.is_active:
            self.view.stop_raster_editing()

    def batched_marker_load(self) -> AbstractContextManager[None]:
        """Apply layer state once for all markers added inside the block."""
        return self.view.batched_layer_state()

    def clear_markers(self) -> None:
        """Removes all markers from the map and resets the layer model."""
        self.cancel_active_session()
        self.feature_actions.refreshing_scene = True
        self.view.clear_markers()
        self._base_marker_positions.clear()
        # Reset layer model — will be recreated when new markers load
        self._layer_model = None

    def get_marker_base_position(self, marker_id: str) -> tuple[float, float] | None:
        """Return the marker's persisted ordinary map position."""
        return self._base_marker_positions.get(marker_id)

    # -- Calibration provided by MapCalibrationMixin -------------------

    # -- Trajectory methods provided by MapTrajectoryMixin ------------

    def _apply_theme_styles(self) -> None:
        """Apply current theme styles to map controls with local QSS."""
        tool_style = StyleHelper.get_tool_button_style()
        self.btn_open_inspector.setStyleSheet(StyleHelper.get_secondary_button_style())
        self.btn_feature_actions.setStyleSheet(StyleHelper.get_secondary_button_style())
        self.layer_panel.btn_feature_actions.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )
        for button in (
            self.btn_new_map,
            self.btn_fit_view,
            self.btn_settings,
            self.btn_parent,
        ):
            button.setStyleSheet(tool_style)

        drawing_style = StyleHelper.get_raster_tool_button_style()
        for button in (
            self.btn_add_marker,
            self.btn_draw_path,
            self.btn_draw_region,
        ):
            button.setStyleSheet(drawing_style)

        toggle_style = StyleHelper.get_toggle_button_style()
        for button in (
            self.btn_snap,
            self.btn_legend_toggle,
            self.btn_temporal_ghosts,
        ):
            button.setStyleSheet(toggle_style)
        self.temporal_outside_button.setStyleSheet(
            StyleHelper.get_secondary_button_style()
        )

        self.btn_confirm_map_edit.setStyleSheet(StyleHelper.get_primary_button_style())
        self.btn_cancel_map_edit.setStyleSheet(StyleHelper.get_secondary_button_style())
        self.overlay_banner.setStyleSheet(StyleHelper.get_overlay_banner_style())
        self.legend_overlay.setStyleSheet(StyleHelper.get_legend_overlay_style())
        self._apply_mode_indicator_style(self._mode_indicator_mode)

    @Slot(dict)
    def _on_theme_changed(self, _theme: dict) -> None:
        """Refresh locally styled map controls after a theme change."""
        self._apply_theme_styles()
        self.border_trace_controls.restyle()
        self.region_edit_tools.restyle()
        self.view._drawing_tool.restyle_preview()

    def _apply_mode_indicator_style(self, mode: str) -> None:
        """Applies themed style to the mode indicator label.

        Args:
            mode: One of 'normal', 'clock', 'draft', 'drawing', 'vertex'.

        """
        self._mode_indicator_mode = mode
        theme = ThemeManager().get_theme()
        color_map = {
            "drawing": theme.get("accent_secondary", "#3498db"),
            "vertex": theme.get("primary", "#e67e22"),
            "normal": theme.get("success", "#2ecc71"),
        }
        bg = color_map.get(mode, theme.get("text_dim", "#aaaaaa"))
        active = mode != "normal"
        self.mode_indicator.setStyleSheet(
            StyleHelper.get_mode_pill_style(bg, active=active)
        )

    def _update_mode_indicator(self) -> None:
        """Update the active mode, instructions, and shared edit actions."""
        self._update_smooth_path_button()
        if self.view.is_placing_marker:
            self.mode_indicator.setText("🔵 PLACING MARKER")
            self._apply_mode_indicator_style("drawing")

            self.overlay_banner.setText(
                "📍 <b>PLACE MARKER</b><br/>"
                "Click the map to set or move its position<br/>"
                "<small>[Enter to Confirm] [Esc to Cancel]</small>"
            )
            self.overlay_banner.show()
            self._update_overlay_position()
            self.view.setCursor(Qt.CursorShape.CrossCursor)

        elif self.view.is_drawing:
            # Drawing Mode
            mode_name = self.view.drawing_mode or "shape"
            self.mode_indicator.setText(f"🔵 DRAWING: {mode_name.title()}")
            self._apply_mode_indicator_style("drawing")

            # Overlay Banner
            banner_text = (
                f"✏️ <b>DRAWING {mode_name.upper()}</b><br/>"
                "Click to add vertices<br/>"
                "<small>[Enter to Confirm] [Esc to Cancel]</small>"
            )
            self.overlay_banner.setText(banner_text)
            self.overlay_banner.show()
            self._update_overlay_position()

        elif self.view.is_editing_vertices:
            # Vertex Editing Mode
            self.mode_indicator.setText("🟣 EDITING VERTICES")
            self._apply_mode_indicator_style("vertex")

            # Overlay Banner
            banner_text = (
                "🔧 <b>VERTEX EDITING</b><br/>"
                "Drag vertices to reshape · Drag midpoints to add<br/>"
                "<small>[Right-click vertex to Delete] "
                "[Enter to Confirm] [Esc to Cancel]</small>"
            )
            self.overlay_banner.setText(banner_text)
            self.overlay_banner.show()
            self._update_overlay_position()

        elif self.view.is_editing_marker_appearance:
            marker = self.view.markers.get(self.view.editing_marker_appearance_id or "")
            size = marker.appearance_edit_size_text if marker is not None else ""
            anchor = (
                marker.appearance_edit_anchor
                if marker is not None
                else MarkerIconAnchor()
            )
            self.mode_indicator.setText(f"🟠 MARKER APPEARANCE · {size}")
            self._apply_mode_indicator_style("vertex")

            self.overlay_banner.setText(
                "🎯 <b>MARKER APPEARANCE</b><br/>"
                "Drag corner to resize · Drag anchor handle to set attachment<br/>"
                f"Size: <b>{size}</b> · "
                f"Anchor: {anchor.x * 100:.0f}%, {anchor.y * 100:.0f}%<br/>"
                "<small>[Enter to Confirm] [Esc to Cancel]</small>"
            )
            self.overlay_banner.show()
            self._update_overlay_position()
            self.view.setCursor(Qt.CursorShape.ArrowCursor)

        elif self.view.is_editing_footprint:
            # Footprint Edit Mode
            self.mode_indicator.setText("🟤 EDITING FOOTPRINT")
            self._apply_mode_indicator_style("drawing")

            # Overlay Banner
            banner_text = (
                "📌 <b>FOOTPRINT EDIT</b><br/>"
                "Drag body to move · Drag corner to scale · "
                "Drag ○ to rotate<br/>"
                "<small>[←→↑↓ nudge] [[ ]] rotate] "
                "[Enter to Confirm] [Esc to Cancel]</small>"
            )
            self.overlay_banner.setText(banner_text)
            self.overlay_banner.show()
            self._update_overlay_position()
            self.view.setCursor(Qt.CursorShape.SizeAllCursor)

        else:
            # Normal Mode
            self.mode_indicator.setText("● Normal")
            self._apply_mode_indicator_style("normal")

            # Overlay Banner
            self.overlay_banner.hide()

            # Normal cursor
            self.view.setCursor(Qt.CursorShape.ArrowCursor)

        self.footprint_controls.setVisible(self.view.is_editing_footprint)
        self.btn_confirm_map_edit.setText(
            "Apply" if self.view.is_editing_footprint else "Confirm"
        )
        self.btn_confirm_map_edit.setToolTip(
            "Apply this placement (Enter on canvas)"
            if self.view.is_editing_footprint
            else "Confirm this map edit (Enter)"
        )
        active = self.active_map_session_mode() is not None
        subtool_active = (
            self.region_edit_tools.active
            or self.view._drawing_tool.trace.active
            or self.neighbor_region_controls.active
        )
        if subtool_active:
            self.neighbor_region_controls.setVisible(
                self.neighbor_region_controls.active
                and not self.view._drawing_tool.trace.active
            )
            self.overlay_banner.hide()
        self.map_edit_action_bar.setVisible(active and not subtool_active)
        self.btn_confirm_map_edit.setEnabled(self.is_active_map_session_valid())
        self.btn_cancel_map_edit.setEnabled(
            active and not self._feature_geometry_edit_pending
        )
        if active:
            self._update_map_edit_action_position()

        self._update_trajectory_edit_action()

    def set_calendar_converter(self, converter: CalendarConverter) -> None:
        """Sets the calendar converter for formatting keyframe date labels."""
        self._calendar_converter = converter
        self.view.set_calendar_converter(converter)
        self.layer_panel.set_calendar_converter(converter)
        self.trajectory_date_input.set_calendar_converter(converter)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle keyboard shortcuts for MapWidget."""
        if self._trajectory_edit_marker_id is not None:
            if event.key() == Qt.Key.Key_Escape:
                if self.trajectory_date_input.isVisible():
                    self.trajectory_date_edit_cancel_requested.emit()
                elif self.btn_cancel_speed_equalization.isVisible():
                    self.trajectory_speed_equalization_cancel_requested.emit()
                else:
                    self.trajectory_cancel_requested.emit()
                event.accept()
                return
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.btn_apply_trajectory.isEnabled():
                    self.trajectory_apply_requested.emit()
                    event.accept()
                    return
            if event.key() == Qt.Key.Key_Delete:
                self._request_trajectory_keyframe_deletion()
                event.accept()
                return
        if self.active_map_session_mode() is not None:
            if handle_control_enter(event, self, self.view):
                return
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.confirm_active_session()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape:
                if not self.cancel_map_subtool():
                    self.cancel_active_session()
                event.accept()
                return
        if event.key() == Qt.Key.Key_Escape:
            if self.view.graphics_scene.selectedItems():
                logger.debug("Esc pressed: Clearing selection")
                self.view.graphics_scene.clearSelection()
                self.view.viewport().update()
                event.accept()
                return

        super().keyPressEvent(event)

    def _update_overlay_position(self) -> None:
        """Centers the overlay banner at the top of the view."""
        if hasattr(self, "overlay_banner") and self.overlay_banner.isVisible():
            view_width = self.view.width()
            banner_width = self.overlay_banner.sizeHint().width()
            x = (view_width - banner_width) // 2
            self.overlay_banner.move(x, 0)
            self.overlay_banner.setFixedWidth(banner_width)

    def _update_map_edit_action_position(self) -> None:
        """Position shared Confirm/Cancel controls at the viewport bottom."""
        if self.map_edit_action_bar.isVisible():
            view_width = self.view.width()
            view_height = self.view.height()
            bar_size = self.map_edit_action_bar.sizeHint()
            self.map_edit_action_bar.resize(bar_size)
            x = (view_width - bar_size.width()) // 2
            y = view_height - bar_size.height() - 20
            self.map_edit_action_bar.move(x, y)
            self.map_edit_action_bar.raise_()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Keep map overlays and shared edit actions positioned on resize."""
        super().resizeEvent(event)
        self._update_overlay_position()
        self._update_map_edit_action_position()
        self._position_legend_overlay()

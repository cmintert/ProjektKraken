"""Interaction Handler for the Map Graphics View.

Manages context menus, drag-and-drop, icon/color pickers, and feature
style dialogs. Keeps UI interaction logic separate from the core view.
"""

import json
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QColorDialog,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QWidget,
)

from src.core.marker_appearance import (
    MARKER_ICON_ANCHOR_ATTRIBUTE,
    MARKER_ICON_ID_ATTRIBUTE,
    MarkerIconAnchor,
)
from src.core.marker_icon import MarkerIconDefinition
from src.core.marker_sizing import (
    MARKER_SIZING_ATTRIBUTE,
    MARKER_SIZING_SOURCE_ATTRIBUTE,
    MarkerSizingSettings,
    MarkerSizingSource,
)
from src.core.style_constants import (
    MAX_BORDER_WIDTH,
    MIN_BORDER_WIDTH,
    V_BORDER,
    V_BORDER_WIDTH,
    V_FILL,
)
from src.core.theme_manager import ThemeManager
from src.gui.dialogs.icon_picker_dialog import IconPickerDialog
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.map.feature_items import PathItem, RegionItem
from src.gui.widgets.map.marker_item import MarkerItem
from src.gui.widgets.numeric_inputs import ScrollSafeDoubleSpinBox
from src.gui.widgets.standard_buttons import StandardButton as QPushButton

if TYPE_CHECKING:
    from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent

    from src.gui.widgets.map.feature_actions import FeatureActionPresenter
    from src.gui.widgets.map.map_graphics_view import MapGraphicsView

logger = logging.getLogger(__name__)


PATH_LINE_STYLES: tuple[tuple[str, list[float]], ...] = (
    ("Solid", []),
    ("Dotted", [1.0, 3.0]),
    ("Short Dash", [4.0, 3.0]),
    ("Long Dash", [10.0, 4.0]),
    ("Dash Dot", [8.0, 3.0, 1.0, 3.0]),
)
"""Named dash patterns available for persisted path strokes."""


def _build_compact_stroke_width_control(
    initial_value: float,
) -> tuple[QWidget, ScrollSafeDoubleSpinBox]:
    """Build a normal-height width field with full-size decrement buttons."""
    width_spin = declare_inspection(
        ScrollSafeDoubleSpinBox(),
        "map.stroke-width|map.appearance|help-inspect-map-stroke-width",
    )
    width_spin.setRange(0.5, 20.0)
    width_spin.setSingleStep(0.5)
    width_spin.setValue(initial_value)
    width_spin.setObjectName("pathStrokeWidthSpin")
    width_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    width_spin.setMinimumHeight(28)

    width_control = QWidget()
    width_layout = QHBoxLayout(width_control)
    width_layout.setContentsMargins(0, 0, 0, 0)
    width_layout.setSpacing(2)
    width_layout.addWidget(width_spin, 1)

    decrease_width = declare_inspection(
        QToolButton(),
        "map.stroke-decrease|map.appearance|help-inspect-map-stroke-decrease",
    )
    decrease_width.setObjectName("pathStrokeWidthDecreaseButton")
    decrease_width.setText("−")
    decrease_width.setToolTip("Decrease stroke width")
    increase_width = declare_inspection(
        QToolButton(),
        "map.stroke-increase|map.appearance|help-inspect-map-stroke-increase",
    )
    increase_width.setObjectName("pathStrokeWidthIncreaseButton")
    increase_width.setText("+")
    increase_width.setToolTip("Increase stroke width")
    for button in (decrease_width, increase_width):
        button.setFixedSize(28, 28)
        button.setAutoRepeat(True)
        button.setAutoRepeatDelay(300)
        button.setStyleSheet(StyleHelper.get_icon_button_style())
    decrease_width.clicked.connect(width_spin.stepDown)
    increase_width.clicked.connect(width_spin.stepUp)
    width_layout.addWidget(decrease_width)
    width_layout.addWidget(increase_width)
    return width_control, width_spin


class InteractionHandler:
    """Manages context menus, drag-and-drop, and picker dialogs.

    Args:
        view: The parent MapGraphicsView.
    """

    def __init__(self, view: "MapGraphicsView") -> None:
        """Initialize map pointer and keyboard interaction handling."""
        self._view = view
        self.feature_presenter: FeatureActionPresenter | None = None
        self._copied_marker_appearance: Optional[dict] = None

    # ------------------------------------------------------------------
    # Context Menus
    # ------------------------------------------------------------------

    def show_marker_context_menu(self, item: MarkerItem, global_pos: QPoint) -> None:
        """Expose the shared marker vocabulary through the secondary gesture."""
        self._show_feature_menu(item, global_pos)

    def _show_feature_menu(
        self, item: MarkerItem | PathItem | RegionItem, global_pos: QPoint
    ) -> None:
        from src.gui.widgets.map.feature_actions import (
            feature_actions,
            item_context,
            populate_feature_menu,
        )

        if self.feature_presenter is not None:
            self.feature_presenter.show_canvas_menu(item, global_pos)
            return
        menu = declare_inspection(
            QMenu(self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-menu-menu|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-menu-menu",
        )
        populate_feature_menu(
            menu,
            feature_actions(item_context(item, self._view)),
            lambda key: self.execute_feature_action(key, item, lambda: True),
        )
        menu.exec(global_pos)

    def execute_feature_action(
        self,
        action_id: str,
        item: MarkerItem | PathItem | RegionItem,
        guard: Callable[[], bool],
    ) -> None:
        """Delegate shared action IDs to the original handlers and signals."""
        common: dict[str, Callable[[], None]] = {
            "neighbor": lambda: self._view.neighbor_region_requested.emit(
                item.marker_id
            ),
            "lock": lambda: self._view.set_feature_locked(item.marker_id, True),
            "unlock": lambda: self._view.unlock_feature(item.marker_id),
            "geometry": lambda: self._view.feature_geometry_edit_requested.emit(
                item.marker_id
            ),
            "base_geometry": lambda: (
                self._view.feature_base_geometry_edit_requested.emit(item.marker_id)
            ),
            "history": lambda: self._view.feature_geometry_manage_requested.emit(
                item.marker_id
            ),
            "journey": lambda: self._view.trajectory_edit_requested.emit(
                item.marker_id
            ),
            "validity": lambda: self._view.temporal_validity_requested.emit(
                item.marker_id
            ),
            "jump": lambda: self._view.temporal_jump_requested.emit(item.marker_id),
            "layers": lambda: self._view.temporal_show_in_layers_requested.emit(
                item.marker_id
            ),
            "delete": lambda: self._view.delete_marker_requested.emit(item.marker_id),
        }
        if not guard():
            return
        if action_id in common:
            common[action_id]()
        elif isinstance(item, MarkerItem):
            self._execute_marker_action(action_id, item, guard)
        elif action_id == "style":
            self.show_feature_style_dialog(item, guard=guard)

    def _execute_marker_action(
        self, action_id: str, item: MarkerItem, guard: Callable[[], bool]
    ) -> None:
        routes: dict[str, Callable[[], None]] = {
            "appearance": lambda: self._view.start_marker_appearance_edit(
                item.marker_id
            ),
            "icon": lambda: self.show_icon_picker(item, guard=guard),
            "copy": lambda: self._copy_marker_appearance(item),
            "paste": lambda: self._paste_marker_appearance(item),
            "anchor": lambda: self._reset_marker_anchor(item),
            "size": lambda: self.show_scale_dialog(item, guard=guard),
            "reset_size": lambda: self._reset_size_to_icon_default(item),
            "border": lambda: self.show_border_strength_dialog(item, guard=guard),
            "fill": lambda: self.show_fill_color_picker(item, guard=guard),
            "border_color": lambda: self.show_border_color_picker(item, guard=guard),
            "no_fill": lambda: self._apply_no_fill(item),
            "no_border": lambda: self._apply_no_border(item),
        }
        callback = routes.get(action_id)
        if callback is not None:
            callback()

    def show_trajectory_context_menu(self, marker_id: str, global_pos: QPoint) -> None:
        """Show actions for a passive trajectory path."""
        menu = declare_inspection(
            QMenu(self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-trajectory-context-menu-menu|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-trajectory-context-menu-menu",
        )
        edit_action = declare_inspection(
            QAction("Edit Trajectory", self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-trajectory-context-menu-edit-action|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-trajectory-context-menu-edit-action",
        )
        edit_action.triggered.connect(
            lambda: self._view.trajectory_edit_requested.emit(marker_id)
        )
        menu.addAction(edit_action)
        menu.exec(global_pos)

    def show_map_background_context_menu(
        self, scene_pos: QPointF, global_pos: QPoint
    ) -> None:
        """Shows context menu for adding features at a specific location.

        Args:
            scene_pos: Scene position where the menu was triggered.
            global_pos: Screen position for the menu.
        """
        norm_x, norm_y = self._view.coord_system.to_normalized(scene_pos)
        menu = declare_inspection(
            QMenu(self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-menu|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-menu",
        )

        add_action = declare_inspection(
            QAction(self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-add-action|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-add-action",
        )
        add_action.setText("Add Marker Here")
        add_action.triggered.connect(
            lambda: self._view.add_marker_requested.emit(norm_x, norm_y)
        )
        menu.addAction(add_action)

        menu.addSeparator()

        draw_path_action = declare_inspection(
            QAction(self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-draw-path-action|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-draw-path-action",
        )
        draw_path_action.setText("Draw Path Here...")
        draw_path_action.triggered.connect(lambda: self._view.start_drawing("path"))
        menu.addAction(draw_path_action)

        draw_region_action = declare_inspection(
            QAction(self._view),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-draw-region-action|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-map-background-context-menu-draw-region-action",
        )
        draw_region_action.setText("Draw Region Here...")
        draw_region_action.triggered.connect(lambda: self._view.start_drawing("region"))
        menu.addAction(draw_region_action)

        menu.exec(global_pos)

    def show_feature_context_menu(
        self, item: PathItem | RegionItem, global_pos: QPoint
    ) -> None:
        """Expose the shared path/region vocabulary through right-click."""
        self._show_feature_menu(item, global_pos)

    def _copy_marker_appearance(self, item: MarkerItem) -> None:
        """Store a validated, semantic-data-free marker appearance snapshot."""
        self._copied_marker_appearance = item.appearance_payload()

    def _paste_marker_appearance(self, item: MarkerItem) -> None:
        """Preview and persist one exact copied appearance."""
        if self._copied_marker_appearance is None:
            return
        if self._view.is_editing_marker_appearance:
            self._view.cancel_marker_appearance_edit()
        payload = dict(self._copied_marker_appearance)
        item.apply_appearance_payload(payload)
        self._view._schedule_label_layout()
        self._view.marker_appearance_changed.emit(item.marker_id, payload)

    def _reset_marker_anchor(self, item: MarkerItem) -> None:
        """Restore the legacy centred anchor as one undoable appearance change."""
        if self._view.is_editing_marker_appearance:
            self._view.cancel_marker_appearance_edit()
        payload = item.appearance_payload()
        payload[MARKER_ICON_ANCHOR_ATTRIBUTE] = MarkerIconAnchor().to_dict()
        item.apply_appearance_payload(payload)
        self._view._schedule_label_layout()
        self._view.marker_appearance_changed.emit(item.marker_id, payload)

    @staticmethod
    def _configure_vector_style_actions(
        item: MarkerItem, actions: tuple[QAction, ...]
    ) -> None:
        """Disable SVG/fallback styling actions for raster marker artwork."""
        enabled = not item.is_raster_icon
        for action in actions:
            action.setEnabled(enabled)
            if not enabled:
                action.setStatusTip("Available for SVG and fallback markers only")

    # ------------------------------------------------------------------
    # Picker Dialogs
    # ------------------------------------------------------------------

    def show_icon_picker(
        self, marker_item: MarkerItem, *, guard: Callable[[], bool] | None = None
    ) -> None:
        """Shows the icon picker dialog for a marker.

        Args:
            marker_item: The marker to change the icon for.
        """
        dialog = IconPickerDialog(
            self._view,
            world_root=self._view._world_root,
            catalog=self._view.marker_icon_catalog,
        )
        self._view.icon_picker_created.emit(dialog)
        if dialog.exec() == QDialog.DialogCode.Accepted and (guard is None or guard()):
            self._view.marker_icon_catalog = dialog._catalog
            definition = dialog.selected_definition
            if definition is None:
                return
            updates = self._icon_definition_updates(marker_item, definition)

            attributes = dict(marker_item._visual_attributes)
            attributes.update(updates)
            marker_item.set_visual_attributes(attributes)
            marker_item.set_icon_definition(definition)
            self._view.marker_visual_style_changed.emit(
                marker_item.marker_id,
                updates,
            )

    @staticmethod
    def _icon_definition_updates(
        marker_item: MarkerItem,
        definition: MarkerIconDefinition,
    ) -> dict[str, object]:
        """Build stable-ID and conditional icon-default size updates."""
        updates: dict[str, object] = {MARKER_ICON_ID_ATTRIBUTE: definition.id}
        if (
            marker_item._visual_attributes.get(MARKER_SIZING_SOURCE_ATTRIBUTE)
            != MarkerSizingSource.ICON_DEFAULT.value
        ):
            return updates
        image_width = marker_item.pixmap_item.boundingRect().width()
        sizing = MarkerSizingSettings.for_map_image_width(
            image_width,
            native_diameter_px=definition.default_native_diameter_px,
        )
        updates[MARKER_SIZING_ATTRIBUTE] = sizing.to_dict()
        updates[MARKER_SIZING_SOURCE_ATTRIBUTE] = MarkerSizingSource.ICON_DEFAULT.value
        return updates

    # ------------------------------------------------------------------
    # Visual Styling Dialogs
    # ------------------------------------------------------------------

    def show_scale_dialog(
        self, marker_item: MarkerItem, *, guard: Callable[[], bool] | None = None
    ) -> None:
        """Show the per-marker size and zoom behavior dialog.

        Args:
            marker_item: The marker to change the scale for.
        """
        from src.gui.widgets.map.marker_size_dialog import MarkerSizeDialog

        pixmap_item = self._view.pixmap_item
        image_width = (
            pixmap_item.boundingRect().width() if pixmap_item is not None else 0.0
        )
        dialog = MarkerSizeDialog(
            MarkerSizingSettings.from_attributes(marker_item._visual_attributes),
            self._view.map_width_meters,
            image_width,
            self._view.transform().m11(),
            self._view,
            target_name=marker_item.label,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and (guard is None or guard()):
            updates = {
                MARKER_SIZING_ATTRIBUTE: dialog.get_settings().to_dict(),
                MARKER_SIZING_SOURCE_ATTRIBUTE: MarkerSizingSource.CUSTOM.value,
            }
            new_attrs = dict(marker_item._visual_attributes)
            new_attrs.update(updates)
            marker_item.set_visual_attributes(new_attrs)
            self._view._schedule_label_layout()
            self._view.marker_visual_style_changed.emit(
                marker_item.marker_id,
                updates,
            )

    def _reset_size_to_icon_default(self, marker_item: MarkerItem) -> None:
        """Restore the current icon's canonical native-scale diameter."""
        definition = self._view.marker_icon_catalog.resolve_attributes(
            marker_item._visual_attributes
        )
        if definition is None:
            return
        image_width = marker_item.pixmap_item.boundingRect().width()
        sizing = MarkerSizingSettings.for_map_image_width(
            image_width,
            native_diameter_px=definition.default_native_diameter_px,
        )
        updates = {
            MARKER_SIZING_ATTRIBUTE: sizing.to_dict(),
            MARKER_SIZING_SOURCE_ATTRIBUTE: MarkerSizingSource.ICON_DEFAULT.value,
        }
        attributes = dict(marker_item._visual_attributes)
        attributes.update(updates)
        marker_item.set_visual_attributes(attributes)
        self._view._schedule_label_layout()
        self._view.marker_visual_style_changed.emit(marker_item.marker_id, updates)

    def show_border_strength_dialog(
        self, marker_item: MarkerItem, *, guard: Callable[[], bool] | None = None
    ) -> None:
        """Shows a dialog to set the marker's border width.

        Args:
            marker_item: The marker to change the border for.
        """
        from PySide6.QtWidgets import (
            QDialogButtonBox,
            QFormLayout,
        )

        from src.gui.widgets.numeric_inputs import (
            ScrollSafeSpinBox,
        )

        dialog = QDialog(self._view)
        dialog.setWindowTitle("Set Border Strength")
        dialog.setMinimumWidth(250)
        layout = QFormLayout(dialog)
        scope = QLabel(
            f"Marker: {marker_item.label} — changes this map feature only. "
            "Group opacity and visibility restrictions still apply."
        )
        scope.setTextFormat(Qt.TextFormat.PlainText)
        scope.setWordWrap(True)
        layout.addRow(scope)

        spin = declare_inspection(
            ScrollSafeSpinBox(),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-border-strength-dialog-spin|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-border-strength-dialog-spin",
        )
        spin.setRange(MIN_BORDER_WIDTH, MAX_BORDER_WIDTH)
        current = marker_item._visual_attributes.get(V_BORDER_WIDTH, 2)
        spin.setValue(int(current))
        layout.addRow("Border Width (px):", spin)

        buttons = declare_inspection(
            QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok
                | QDialogButtonBox.StandardButton.Cancel
            ),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-border-strength-dialog-buttons|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-border-strength-dialog-buttons",
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted and (guard is None or guard()):
            updates = {V_BORDER_WIDTH: spin.value()}
            new_attrs = dict(marker_item._visual_attributes)
            new_attrs.update(updates)
            marker_item.set_visual_attributes(new_attrs)
            self._view.marker_visual_style_changed.emit(
                marker_item.marker_id,
                updates,
            )

    def show_fill_color_picker(
        self, marker_item: MarkerItem, *, guard: Callable[[], bool] | None = None
    ) -> None:
        """Shows a color picker for the marker's visual fill color.

        Args:
            marker_item: The marker to change the fill color for.
        """
        from src.services.visual_resolver import VisualResolver

        initial = VisualResolver.resolve_fill(
            marker_item._visual_attributes, marker_item.object_type
        )
        color = QColorDialog.getColor(QColor(initial), self._view, "Select Fill Color")
        if color.isValid() and (guard is None or guard()):
            color_hex = color.name().upper()
            updates = {V_FILL: color_hex}
            new_attrs = dict(marker_item._visual_attributes)
            new_attrs.update(updates)
            marker_item._custom_color = color_hex
            marker_item._color = QColor(color_hex)
            marker_item.set_visual_attributes(new_attrs)
            self._view.marker_visual_style_changed.emit(
                marker_item.marker_id,
                updates,
            )

    def show_border_color_picker(
        self, marker_item: MarkerItem, *, guard: Callable[[], bool] | None = None
    ) -> None:
        """Shows a color picker for the marker's border color.

        Args:
            marker_item: The marker to change the border color for.
        """
        from src.services.visual_resolver import VisualResolver

        initial = VisualResolver.resolve_border_color(
            marker_item._visual_attributes, marker_item.object_type
        )
        color = QColorDialog.getColor(
            QColor(initial), self._view, "Select Border Color"
        )
        if color.isValid() and (guard is None or guard()):
            color_hex = color.name().upper()
            updates = {V_BORDER: color_hex}
            new_attrs = dict(marker_item._visual_attributes)
            new_attrs.update(updates)
            marker_item.set_visual_attributes(new_attrs)
            self._view.marker_visual_style_changed.emit(
                marker_item.marker_id,
                updates,
            )

    def show_feature_style_dialog(
        self, item: PathItem | RegionItem, *, guard: Callable[[], bool] | None = None
    ) -> None:
        """Opens an inline dialog to edit a feature's visual style.

        Args:
            item: The PathItem or RegionItem to edit.
        """
        from PySide6.QtWidgets import (
            QDialogButtonBox,
            QFormLayout,
        )

        from src.gui.widgets.choice_inputs import ScrollSafeComboBox
        from src.gui.widgets.map.feature_items import (
            DEFAULT_REGION_FILL_COLOR,
            DEFAULT_STROKE_COLOR,
            DEFAULT_STROKE_WIDTH,
        )

        dialog = QDialog(self._view)
        dialog.setStyleSheet(StyleHelper.get_dialog_base_style())
        dialog.setWindowTitle(f"Edit {item.label} Style")
        dialog.setMinimumWidth(300)
        layout = QFormLayout(dialog)
        scope = QLabel(
            f"{item.label} — changes this map feature only. "
            "Group opacity and visibility restrictions still apply."
        )
        scope.setTextFormat(Qt.TextFormat.PlainText)
        scope.setWordWrap(True)
        layout.addRow(scope)

        # Stroke color
        stroke_init = _safe_color_css(
            item._style.get("stroke_color", DEFAULT_STROKE_COLOR)
        )
        stroke_btn = declare_inspection(
            QPushButton(stroke_init),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-stroke-btn|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-stroke-btn",
        )
        self._set_color_swatch(stroke_btn, stroke_init)
        _stroke_color = [stroke_init]

        def _pick_stroke() -> None:
            c = QColorDialog.getColor(QColor(_stroke_color[0]), dialog, "Stroke Color")
            if c.isValid():
                safe = c.name()
                _stroke_color[0] = safe
                stroke_btn.setText(safe)
                self._set_color_swatch(stroke_btn, safe)

        stroke_btn.clicked.connect(_pick_stroke)
        layout.addRow("Stroke Color:", stroke_btn)

        # Stroke width
        width_control, width_spin = _build_compact_stroke_width_control(
            item._style.get("stroke_width", DEFAULT_STROKE_WIDTH)
        )
        layout.addRow("Stroke Width:", width_control)

        line_style_combo: ScrollSafeComboBox | None = None
        if isinstance(item, PathItem):
            line_style_combo = declare_inspection(
                ScrollSafeComboBox(),
                "src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-line-style-combo|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-line-style-combo",
            )
            current_pattern = item._dash_pattern()
            if current_pattern not in [pattern for _, pattern in PATH_LINE_STYLES]:
                pattern_text = ", ".join(str(value) for value in current_pattern)
                line_style_combo.addItem(
                    f"Custom ({pattern_text})" if pattern_text else "Custom (solid)",
                    list(current_pattern),
                )
            for name, pattern in PATH_LINE_STYLES:
                line_style_combo.addItem(name, pattern)

            for index in range(line_style_combo.count()):
                if line_style_combo.itemData(index) == current_pattern:
                    line_style_combo.setCurrentIndex(index)
                    break
            layout.addRow("Line Style:", line_style_combo)

        # Fill color (regions only)
        fill_btn: Optional[QPushButton] = None
        _fill_color: list = [None]
        if isinstance(item, RegionItem):
            fill_init = _safe_color_css(
                item._style.get("fill_color", DEFAULT_REGION_FILL_COLOR),
                preserve_alpha=True,
            )
            fill_btn = declare_inspection(
                QPushButton(fill_init),
                "src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-fill-btn|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-fill-btn",
            )
            self._set_color_swatch(fill_btn, fill_init)
            _fill_color = [fill_init]

            def _pick_fill() -> None:
                c = QColorDialog.getColor(
                    QColor(_fill_color[0]),
                    dialog,
                    "Fill Color",
                    QColorDialog.ColorDialogOption.ShowAlphaChannel,
                )
                if c.isValid():
                    _fill_color[0] = c.name(QColor.NameFormat.HexArgb)
                    fill_btn.setText(_fill_color[0])
                    self._set_color_swatch(fill_btn, _fill_color[0])

            fill_btn.clicked.connect(_pick_fill)
            layout.addRow("Fill Color:", fill_btn)

        buttons = declare_inspection(
            QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok
                | QDialogButtonBox.StandardButton.Cancel
            ),
            "src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-buttons|map.features|help-inspect-src-gui-widgets-map-interaction-handler-interactionhandler-show-feature-style-dialog-buttons",
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted and (guard is None or guard()):
            new_style = dict(item._style)
            new_style["stroke_color"] = _stroke_color[0]
            new_style["stroke_width"] = width_spin.value()
            if line_style_combo is not None:
                selected_pattern = line_style_combo.currentData()
                if isinstance(selected_pattern, list):
                    new_style["dash_pattern"] = list(selected_pattern)
            if isinstance(item, RegionItem) and _fill_color[0]:
                new_style["fill_color"] = _fill_color[0]

            item._style = new_style
            item.update()
            self._view.feature_style_changed.emit(item.marker_id, new_style)
            logger.info(f"Style updated for {item.marker_id}: {new_style}")

    @staticmethod
    def _set_color_swatch(button: QPushButton, color: str) -> None:
        """Draw authored map color separately from theme-owned button chrome."""
        from PySide6.QtGui import QIcon, QPixmap

        swatch = QPixmap(16, 16)
        swatch.fill(QColor(color))
        button.setIcon(QIcon(swatch))
        button.setStyleSheet(StyleHelper.get_secondary_button_style())

    def _apply_no_fill(self, marker_item: MarkerItem) -> None:
        """Sets the marker fill to transparent (no fill).

        Args:
            marker_item: The marker to update.
        """
        updates = {V_FILL: "none"}
        new_attrs = dict(marker_item._visual_attributes)
        new_attrs.update(updates)
        marker_item._custom_color = "none"
        marker_item.set_visual_attributes(new_attrs)
        self._view.marker_visual_style_changed.emit(marker_item.marker_id, updates)
        logger.info(f"No fill applied to marker {marker_item.marker_id}")

    def _apply_no_border(self, marker_item: MarkerItem) -> None:
        """Sets the marker border to invisible (no border).

        Args:
            marker_item: The marker to update.
        """
        updates = {V_BORDER: "none", V_BORDER_WIDTH: 0}
        new_attrs = dict(marker_item._visual_attributes)
        new_attrs.update(updates)
        marker_item.set_visual_attributes(new_attrs)
        self._view.marker_visual_style_changed.emit(marker_item.marker_id, updates)
        logger.info(f"No border applied to marker {marker_item.marker_id}")

    # ------------------------------------------------------------------
    # Drag and Drop
    # ------------------------------------------------------------------

    def handle_drag_enter(self, event: "QDragEnterEvent") -> None:
        """Accept drag events with our custom MIME type.

        Args:
            event: The drag enter event.
        """
        from src.gui.widgets.unified_list import KRAKEN_ITEM_MIME_TYPE

        if event.mimeData().hasFormat(KRAKEN_ITEM_MIME_TYPE):
            event.acceptProposedAction()
            self._show_drop_hint()
        else:
            event.ignore()

    def handle_drag_move(self, event: "QDragMoveEvent") -> None:
        """Allow drop only over the map pixmap.

        Args:
            event: The drag move event.
        """
        from src.gui.widgets.unified_list import KRAKEN_ITEM_MIME_TYPE

        if not event.mimeData().hasFormat(KRAKEN_ITEM_MIME_TYPE):
            event.ignore()
            return

        if not self._view.pixmap_item:
            event.ignore()
            return

        scene_pos = self._view.mapToScene(event.position().toPoint())
        item_pos = self._view.pixmap_item.mapFromScene(scene_pos)
        if self._view.pixmap_item.contains(item_pos):
            event.acceptProposedAction()
            self._show_drop_hint()
        else:
            event.ignore()
            self._hide_drop_hint()

    def handle_drag_leave(self) -> None:
        """Handle drag leave event."""
        self._hide_drop_hint()

    def handle_drop(self, event: "QDropEvent") -> None:
        """Handle drop of item from Project Explorer.

        Args:
            event: The drop event.
        """
        self._hide_drop_hint()
        from src.gui.widgets.unified_list import KRAKEN_ITEM_MIME_TYPE

        if not event.mimeData().hasFormat(KRAKEN_ITEM_MIME_TYPE):
            event.ignore()
            return

        if not self._view.pixmap_item:
            event.ignore()
            return

        scene_pos = self._view.mapToScene(event.position().toPoint())
        item_pos = self._view.pixmap_item.mapFromScene(scene_pos)
        if not self._view.pixmap_item.contains(item_pos):
            event.ignore()
            return

        norm_x, norm_y = self._view.coord_system.to_normalized(scene_pos)
        norm_x, norm_y = self._view.coord_system.clamp_normalized(norm_x, norm_y)

        if not self._handle_drop_data(event, norm_x, norm_y):
            event.ignore()

    def _show_drop_hint(self) -> None:
        """Show the drag-and-drop overlay."""
        overlay = self._view._drop_hint_overlay
        if overlay:
            overlay.setGeometry(self._view.viewport().rect())
            overlay.show()
            overlay.raise_()

    def _hide_drop_hint(self) -> None:
        """Hide the drag-and-drop overlay."""
        overlay = self._view._drop_hint_overlay
        if overlay:
            overlay.hide()

    def _handle_drop_data(
        self, event: "QDropEvent", norm_x: float, norm_y: float
    ) -> bool:
        """Parses drop data and emits marker request.

        Args:
            event: The drop event.
            norm_x: Normalized X coordinate.
            norm_y: Normalized Y coordinate.

        Returns:
            True if the drop was handled.
        """
        from src.gui.widgets.unified_list import KRAKEN_ITEM_MIME_TYPE

        try:
            data_bytes = event.mimeData().data(KRAKEN_ITEM_MIME_TYPE).data()
            data = json.loads(bytes(data_bytes).decode("utf-8"))

            item_id = data.get("id")
            item_type = data.get("type")
            item_name = data.get("name", "Unknown")

            if item_id and item_type:
                self._view.marker_drop_requested.emit(
                    item_id, item_type, item_name, norm_x, norm_y
                )
                event.acceptProposedAction()
                logger.info(
                    f"Dropped {item_type} '{item_name}' at ({norm_x:.3f}, {norm_y:.3f})"
                )
                return True
        except Exception as e:
            logger.error(f"Failed to parse drop data: {e}")

        return False


def _safe_color_css(color_str: str, *, preserve_alpha: bool = False) -> str:
    """Validates a color string for safe use in QSS stylesheets.

    Args:
        color_str: A candidate color string.
        preserve_alpha: Return Qt's ``#AARRGGBB`` form instead of dropping
            the alpha channel.

    Returns:
        A validated hex color safe for use in CSS.
    """
    c = QColor(color_str)
    if c.isValid():
        name_format = (
            QColor.NameFormat.HexArgb if preserve_alpha else QColor.NameFormat.HexRgb
        )
        return c.name(name_format)
    return ThemeManager().get_theme().get("text_dim", "#808080").lower()

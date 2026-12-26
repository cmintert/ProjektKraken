"""Controls for the parts and holes of the region being edited."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QVBoxLayout, QWidget

from src.core.region_draft import part_holes, region_piece
from src.core.region_geometry import Geometry
from src.gui.constants import MAP_LAYER_Z_UI_OVERLAY
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.widgets.action_flow_layout import ActionFlowLayout
from src.gui.widgets.editor_presentation import DisclosureButton
from src.gui.widgets.map.region_paths import region_path
from src.gui.widgets.map.region_preview import RegionPreview
from src.gui.widgets.map.region_subtool import RegionSubtool

if TYPE_CHECKING:
    from src.gui.widgets.map.map_graphics_view import MapGraphicsView


def _counted(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


class RegionPartsControls(RegionSubtool):
    """Offer part and hole changes; the session owner applies them."""

    add_requested = Signal(object)
    remove_part_requested = Signal(int)
    remove_hole_requested = Signal(int, int)

    def __init__(self, view: "MapGraphicsView", parent: QWidget) -> None:
        """Build the disclosure, the piece picker and the drawing step."""
        super().__init__(view, parent)
        self._target_label = "this region"
        self._geometry: Geometry | None = None
        self._holes: tuple[int, ...] = ()
        self._merged: Geometry | None = None
        self._merge_overlay: RegionPreview | None = None
        self._drawing = False
        self._suspended = False

        layout = QVBoxLayout(self)
        StyleHelper.apply_panel_spacing(layout)
        self.disclosure = DisclosureButton("Parts and holes", self, role="quiet")
        self.disclosure.toggled.connect(self._refresh)
        layout.addWidget(self.disclosure)
        self.notice = QLabel(self)
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.caption = QLabel("Part or hole to remove:", self)
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)
        self.pieces = declare_inspection(
            QComboBox(self),
            "region-piece|map.historical-geometry|help-inspect-region-piece",
        )
        self.pieces.setAccessibleName("Part or hole to remove")
        self.pieces.setPlaceholderText("Choose a part or hole")
        self.pieces.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.caption.setBuddy(self.pieces)
        self.pieces.currentIndexChanged.connect(self._refresh)
        layout.addWidget(self.pieces)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        actions = ActionFlowLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        self.add = self._button("Add part", self._start_drawing, actions)
        self.add.setToolTip("Draw another separate area that belongs to this region.")
        self.remove_part = self._button("Remove part", self._remove, actions)
        self.remove_hole = self._button("Remove hole", self._remove, actions)
        self.use = self._button("Use part", self._request_part, actions)
        self.cancel = self._button("Cancel part", self.close_step, actions)
        actions.addStretch()
        layout.addLayout(actions)
        for control in (
            self.disclosure,
            self.add,
            self.remove_part,
            self.remove_hole,
            self.use,
            self.cancel,
        ):
            self._own_enter(control)
        self.set_target(None)
        self.restyle()

    @staticmethod
    def _own_enter(button: QAbstractButton) -> None:
        """Let Enter press the focused control instead of saving the edit."""
        shortcut = QShortcut(button)
        shortcut.setKeys(
            [QKeySequence(Qt.Key.Key_Return), QKeySequence(Qt.Key.Key_Enter)]
        )
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(button.click)

    @property
    def active(self) -> bool:
        """Whether a new part is being drawn."""
        return self._drawing

    @property
    def has_draft(self) -> bool:
        """Whether a new part has any vertices."""
        return self._drawing and bool(self._points)

    def set_target(self, object_id: str | None, label: str = "") -> None:
        """Start collapsed for a new target, or hide without one."""
        self.close_step()
        self._target_label = label or "this region"
        self._geometry = None
        self._holes = ()
        self._merged = None
        self.notice.clear()
        self.disclosure.setChecked(False)
        self._refill()
        self.setVisible(object_id is not None)
        self._refresh()

    def show_draft(
        self, geometry: Geometry, merged: Geometry | None = None, notice: str = ""
    ) -> None:
        """Render the draft and what saving will merge.

        Args:
            geometry: The working copy, with parts as the creator left them.
            merged: The shape to save when it differs from the working copy.
            notice: Names the parts that will merge.
        """
        holes = part_holes(geometry)
        had_several = len(self._holes) > 1
        self._geometry, self._merged = geometry, merged
        self.notice.setText(notice)
        if holes != self._holes:
            self._holes = holes
            self._refill()
            if len(holes) > 1 and not had_several:
                self.disclosure.setChecked(True)
        self._refresh()

    def set_suspended(self, suspended: bool) -> None:
        """Step aside while another step owns the map."""
        self._suspended = suspended
        self._refresh()

    def _refill(self) -> None:
        self.pieces.blockSignals(True)
        self.pieces.clear()
        for part, holes in enumerate(self._holes):
            self.pieces.addItem(f"Part {part + 1}", (part, None))
            for hole in range(holes):
                self.pieces.addItem(f"Part {part + 1}, hole {hole + 1}", (part, hole))
        self.pieces.setCurrentIndex(-1)
        self.pieces.blockSignals(False)
        title = "Parts and holes"
        if self._holes:
            title += f": {_counted(len(self._holes), 'part')}"
        if any(self._holes):
            title += f", {_counted(sum(self._holes), 'hole')}"
        self.disclosure.setText(title)
        self.disclosure.setAccessibleName(title)

    def _start_drawing(self) -> None:
        self._clear_overlay()
        self._points.clear()
        self._set_drawing(True)
        self.message.setText(
            f"Draw another part of {self._target_label}, then choose Use part."
        )
        self._view.setFocus(Qt.FocusReason.OtherFocusReason)

    def handle_mouse_press(self, pos: QPointF) -> bool:
        """Collect a vertex of the new part."""
        if not self.active:
            return False
        self._add_vertex(pos)
        self._refresh()
        return True

    def confirm_step(self) -> bool:
        """Use the drawn part on Enter."""
        if not self.active:
            return False
        self._request_part()
        return True

    def _request_part(self) -> None:
        if self._outline_ready:
            self.add_requested.emit(self._drawing_geometry())

    def reject_part(self, explanation: str) -> None:
        """Keep the drawn outline and say why it cannot be used."""
        self.message.setText(
            f"Cannot use this part. {explanation} "
            "Add more points, or cancel the part and draw it again."
        )

    def close_step(self) -> bool:
        """Discard the drawn part and keep the region edit."""
        if not self.active:
            return False
        self._points.clear()
        self._set_drawing(False)
        self._view.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _set_drawing(self, drawing: bool) -> None:
        self._drawing = drawing
        self._clear_overlay()
        self._refresh()
        self._view._vertex_editor.set_handles_visible(not drawing)
        self.mode_changed.emit()

    def _remove(self) -> None:
        piece = self.pieces.currentData()
        if piece is None:
            return
        part, hole = piece
        # The pressed button is about to be disabled.
        self.pieces.setFocus(Qt.FocusReason.OtherFocusReason)
        if hole is None:
            self.remove_part_requested.emit(part)
        else:
            self.remove_hole_requested.emit(part, hole)

    def rebind_preview(self) -> None:
        """Restore the drawing step after the target scene item is rebuilt."""
        if self.active:
            self._view._vertex_editor.set_handles_visible(False)
            if len(self._points) > 1:
                self._clear_overlay()
                self._show_geometry((self._drawing_geometry(),))

    def restyle(self) -> None:
        """Refresh styles and visible overlays after a theme switch."""
        for button in (self.add, self.use, self.cancel):
            button.setStyleSheet(StyleHelper.get_action_role_style("secondary"))
        for button in (self.remove_part, self.remove_hole):
            button.setStyleSheet(StyleHelper.get_action_role_style("destructive"))
        for overlay in (self._overlay, self._merge_overlay):
            if overlay is not None:
                overlay.restyle()

    def _refresh(self) -> None:
        browsing = not self._drawing and not self._suspended
        expanded = browsing and self.disclosure.isChecked()
        self.disclosure.setVisible(browsing)
        self.notice.setVisible(browsing and bool(self.notice.text()))
        for widget in (
            self.caption,
            self.pieces,
            self.add,
            self.remove_part,
            self.remove_hole,
        ):
            widget.setVisible(expanded)
        self.message.setVisible(self._drawing)
        self.use.setVisible(self._drawing)
        self.use.setEnabled(self._outline_ready)
        self.use.setToolTip(
            "Keep this part in the working copy; Confirm saves it."
            if self._outline_ready
            else "Place at least three points first."
        )
        self.cancel.setVisible(self._drawing)
        self._refresh_removal()
        self._refresh_overlays(expanded, browsing)

    def _refresh_removal(self) -> None:
        part, hole = self.pieces.currentData() or (None, None)
        several = len(self._holes) > 1
        self.remove_part.setEnabled(part is not None and hole is None and several)
        self.remove_part.setToolTip(
            "A region needs at least one part."
            if not several
            else "Remove the chosen part from the working copy."
            if self.remove_part.isEnabled()
            else "Choose a part first."
        )
        self.remove_hole.setEnabled(hole is not None)
        self.remove_hole.setToolTip(
            "Fill the chosen hole in the working copy."
            if hole is not None
            else "Choose a hole first."
        )

    def _refresh_overlays(self, expanded: bool, browsing: bool) -> None:
        if not self._drawing:
            piece = self.pieces.currentData() if expanded else None
            if piece is None or self._geometry is None:
                self._clear_overlay()
            else:
                self._show_geometry((region_piece(self._geometry, *piece),))
                if self._overlay is not None:
                    self._overlay.setZValue(MAP_LAYER_Z_UI_OVERLAY - 1)
        pixmap = self._view.pixmap_item
        if not browsing or self._merged is None or pixmap is None:
            if self._merge_overlay is not None:
                self._merge_overlay.clear()
                self._merge_overlay = None
            return
        if self._merge_overlay is None:
            self._merge_overlay = RegionPreview(self._view.graphics_scene)
            # Vertices stay visible and draggable above the outcome.
            self._merge_overlay.setZValue(MAP_LAYER_Z_UI_OVERLAY - 1)
        self._merge_overlay.show_path(
            region_path(self._merged, pixmap.sceneBoundingRect()), filled=True
        )

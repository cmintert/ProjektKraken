"""Shared outline drawing for the steps inside a region edit session."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import QVBoxLayout, QWidget

from src.core.region_geometry import MIN_REGION_VERTICES, Geometry, Point
from src.gui.widgets.action_flow_layout import ActionFlowLayout
from src.gui.widgets.map.region_paths import region_path
from src.gui.widgets.map.region_preview import RegionPreview
from src.gui.widgets.standard_buttons import StandardButton

if TYPE_CHECKING:
    from src.gui.widgets.map.map_graphics_view import MapGraphicsView


class RegionSubtool(QWidget):
    """Collect an outline on the map and show it without touching the draft."""

    mode_changed = Signal()

    def __init__(self, view: "MapGraphicsView", parent: QWidget) -> None:
        """Bind the map whose clicks this step may own."""
        super().__init__(parent)
        self._view = view
        self._points: list[Point] = []
        self._overlay: RegionPreview | None = None

    @property
    def active(self) -> bool:
        """Whether this step owns the current authoring interaction."""
        raise NotImplementedError

    @property
    def has_draft(self) -> bool:
        """Whether closing this step would discard creator input."""
        raise NotImplementedError

    def close_step(self) -> bool:
        """Discard this step only; report whether it was open."""
        raise NotImplementedError

    def confirm_step(self) -> bool:
        """Handle Enter within this step; report whether it was open."""
        raise NotImplementedError

    def handle_mouse_press(self, pos: QPointF) -> bool:
        """Consume a map click while this step is open."""
        raise NotImplementedError

    def _button(
        self,
        label: str,
        callback: Callable[[], object],
        layout: QVBoxLayout | ActionFlowLayout,
    ) -> StandardButton:
        button = StandardButton(label, self)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    @property
    def _outline_ready(self) -> bool:
        return len(self._points) >= MIN_REGION_VERTICES

    def _add_vertex(self, pos: QPointF) -> None:
        """Append a snapped map position; ignore clicks outside the image."""
        pixmap = self._view.pixmap_item
        if pixmap is None or not pixmap.contains(pixmap.mapFromScene(pos)):
            return
        snap = self._view._snapping_manager.snap_point(pos, self._view.transform())
        x, y = self._view.coord_system.to_normalized(snap.pos if snap.snapped else pos)
        point = self._view.coord_system.clamp_normalized(x, y)
        if not self._points or self._points[-1] != point:
            self._points.append(point)
        if len(self._points) > 1:
            self._show_geometry((self._drawing_geometry(),))

    def _drawing_geometry(self) -> Geometry:
        return [{"x": x, "y": y} for x, y in self._points]

    def _show_geometry(
        self, geometries: tuple[Geometry, ...], *, filled: bool = False
    ) -> None:
        pixmap = self._view.pixmap_item
        if pixmap is None:
            return
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.OddEvenFill)
        for geometry in geometries:
            path.addPath(region_path(geometry, pixmap.sceneBoundingRect()))
        if self._overlay is None:
            self._overlay = RegionPreview(self._view.graphics_scene)
        self._overlay.show_path(path, filled=filled)

    def _clear_overlay(self) -> None:
        if self._overlay is not None:
            self._overlay.clear()
            self._overlay = None

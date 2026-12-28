"""Show what a proposed map change would do, before it is applied."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QBoxLayout, QDialog, QSizePolicy, QVBoxLayout, QWidget

from src.core.region_geometry import Geometry, geometry_rings, ring_points
from src.core.theme_manager import ThemeManager
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.map.region_paths import region_path, scene_point
from src.gui.widgets.wrapping_buttons import WrappingPushButton
from src.gui.widgets.wrapping_choices import WrappingCheckBox
from src.gui.widgets.wrapping_labels import wrapping_label
from src.gui.workers.map_image_loader import MapImage

_HELP = "mcp.enable|integrations.mcp|help-mcp-enable"
_HEADINGS = {
    "new_map": "New map",
    "new_layer": "New layer",
    "layer_change": "Layer change",
    "new_feature": "New on the map",
    "base_correction": "Correction from the start",
    "new_state": "Dated change",
    "state_correction": "Correction of a dated shape",
    "state_retime": "New date for a dated shape",
    "state_removal": "Removal of a dated shape",
    "unchecked": "Requested shape",
}
_SIDE_BY_SIDE = 420
_MARGIN = 0.4
_SMALLEST_VIEW = 0.12
_MARKER_RADIUS = 7.0
_LINE, _HALO = 2.5, 5.0

Shape = Geometry | dict[str, float]


def _is_position(shape: Any) -> bool:
    return isinstance(shape, dict) and set(shape) == {"x", "y"}


def _points(shape: Any) -> list[tuple[float, float]]:
    """Return every vertex, or nothing for a shape that cannot be drawn."""
    if not shape:
        return []
    try:
        if _is_position(shape):
            return [(float(shape["x"]), float(shape["y"]))]
        return [point for ring in geometry_rings(shape) for point in ring_points(ring)]
    except (KeyError, TypeError, ValueError, AttributeError):
        return []


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def describe_shape(shape: Any, feature_type: str) -> str:
    """Say in words what the drawing shows."""
    points = _points(shape)
    if not points:
        return "Nothing to show"
    if _is_position(shape):
        return "Marker position"
    if feature_type == "path":
        return "Path with " + _count(len(points), "point")
    if isinstance(shape, dict) and "polygons" in shape:
        parts = len(shape["polygons"])
        holes = sum(len(part["holes"]) for part in shape["polygons"])
    else:
        parts = 1
        holes = len(shape["holes"]) if isinstance(shape, dict) else 0
    return (
        "Region with "
        + _count(parts, "part")
        + (" and " + _count(holes, "hole") if holes else "")
    )


class ShapeCanvas(QWidget):
    """Paint one shape on its map. It takes no input."""

    def __init__(
        self,
        background: MapImage,
        feature_type: str,
        shape: Any,
        previous: Any,
        area: QRectF,
        parent: QWidget | None = None,
    ) -> None:
        """Bind the shape and, for comparison, the one that it replaces."""
        super().__init__(parent)
        self._background, self._type = background, feature_type
        self._shape, self._previous, self._area = shape, previous, area
        self.setMinimumSize(150, 120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        background.changed.connect(self.update)

    def sizeHint(self) -> QSize:
        """Leave room to recognize a shape."""
        return QSize(260, 190)

    def show_area(self, area: QRectF) -> None:
        """Change which part of the map is visible."""
        self._area = area
        self.update()

    def _map_rect(self) -> QRectF:
        """Place the whole map so that the wanted area fills the canvas."""
        image = self._background.image
        ratio = image.width() / image.height() if not image.isNull() else 1.5
        scale = min(
            self.width() / (self._area.width() * ratio),
            self.height() / self._area.height(),
        )
        size = QPointF(ratio * scale, scale)
        centre = self._area.center()
        return QRectF(
            self.width() / 2 - centre.x() * size.x(),
            self.height() / 2 - centre.y() * size.y(),
            size.x(),
            size.y(),
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw the map, the earlier outline and then the shape."""
        theme = ThemeManager().get_theme()
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        painter.fillRect(self.rect(), QColor(theme["surface"]))
        rect = self._map_rect()
        image = self._background.image
        if image.isNull():
            painter.setPen(QColor(theme["text_main"]))
            text = "No map image" if self._background.finished else "Loading map…"
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter,
                text,
            )
        else:
            painter.drawImage(rect, image)
        self._draw(painter, rect, self._previous, theme, dashed=True)
        self._draw(painter, rect, self._shape, theme, dashed=False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme["mode_border"]), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()

    def _path(self, shape: Any, rect: QRectF) -> QPainterPath:
        points = _points(shape)
        path = QPainterPath()
        if not points:
            return path
        if _is_position(shape):
            path.addEllipse(
                scene_point(points[0], rect), _MARKER_RADIUS, _MARKER_RADIUS
            )
        elif self._type == "path":
            path.moveTo(scene_point(points[0], rect))
            for point in points[1:]:
                path.lineTo(scene_point(point, rect))
        else:
            path = region_path(shape, rect)
        return path

    def _draw(
        self,
        painter: QPainter,
        rect: QRectF,
        shape: Any,
        theme: dict[str, Any],
        *,
        dashed: bool,
    ) -> None:
        path = self._path(shape, rect)
        if path.isEmpty():
            return
        # The halo keeps both lines visible on light and dark maps.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme["app_bg"]), _HALO))
        painter.drawPath(path)
        color = QColor(theme["text_main" if dashed else "selection_bg"])
        if not dashed and self._type != "path":
            painter.fillPath(path, QBrush(color, Qt.BrushStyle.Dense6Pattern))
        style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        painter.setPen(QPen(color, _LINE, style))
        painter.drawPath(path)


class MapChangePreview(QWidget):
    """Explain one map change in words and compare its shapes on the map."""

    def __init__(
        self,
        change: dict[str, Any],
        background: MapImage,
        parent: QWidget | None = None,
        *,
        enlarged: bool = False,
    ) -> None:
        """Describe a detached change. Nothing here can alter it."""
        super().__init__(parent)
        self._change, self._background = change, background
        self.canvases: list[ShapeCanvas] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = _HEADINGS.get(change["change"], "Map change")
        if change["map_name"]:
            heading += f" · {change['map_name']}"
        for text in (heading, change["summary"], *change["notes"]):
            layout.addWidget(wrapping_label(text))
        before, after = change["before"], change["after"]
        self._close = self._bounds(before, after)
        self._panes = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        layout.addLayout(self._panes, 1)
        self.whole: WrappingCheckBox | None = None
        self.enlarge: WrappingPushButton | None = None
        if change["change"] == "new_map":
            self._pane("New map", None, None)
            return
        if not _points(before) and not _points(after):
            return
        if _points(before):
            self._pane("Before", before, None)
        if _points(after):
            title = "After" if _points(before) else "New"
            self._pane(title, after, before)
        if _points(before) and _points(after):
            layout.addWidget(
                wrapping_label(
                    "The dashed line in the second picture is the old shape."
                )
            )
        self.whole = declare_inspection(WrappingCheckBox("Show whole map"), _HELP)
        self.whole.setAccessibleName("Show whole map")
        self.whole.toggled.connect(self._show_whole)
        layout.addWidget(self.whole)
        if not enlarged:
            self.enlarge = declare_inspection(
                WrappingPushButton("Enlarge comparison"), _HELP
            )
            self.enlarge.clicked.connect(self._enlarge)
            layout.addWidget(self.enlarge)
            connect_theme(self, self._theme)
            self._theme()

    def _theme(self) -> None:
        if self.enlarge is not None:
            self.enlarge.setStyleSheet(StyleHelper.get_action_role_style("secondary"))
        for canvas in self.canvases:
            canvas.update()

    def _pane(self, title: str, shape: Any, previous: Any) -> None:
        kind = self._change.get("feature_type", "region")
        text = title
        if shape is not None:
            text += ": " + describe_shape(shape, kind)
        pane = QWidget()
        column = QVBoxLayout(pane)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(wrapping_label(text))
        canvas = ShapeCanvas(self._background, kind, shape, previous, self._close)
        canvas.setAccessibleName(text)
        canvas.setAccessibleDescription(self._change["summary"])
        column.addWidget(canvas, 1)
        self.canvases.append(canvas)
        self._panes.addWidget(pane, 1)

    @staticmethod
    def _bounds(*shapes: Any) -> QRectF:
        """Frame every compared shape with some of the map around it."""
        points = [point for shape in shapes for point in _points(shape)]
        if not points:
            return QRectF(0, 0, 1, 1)
        xs, ys = zip(*points, strict=True)
        width = max(max(xs) - min(xs), _SMALLEST_VIEW) * (1 + _MARGIN)
        height = max(max(ys) - min(ys), _SMALLEST_VIEW) * (1 + _MARGIN)
        return QRectF(
            (min(xs) + max(xs) - width) / 2,
            (min(ys) + max(ys) - height) / 2,
            width,
            height,
        )

    def _show_whole(self, checked: bool) -> None:
        for canvas in self.canvases:
            canvas.show_area(QRectF(0, 0, 1, 1) if checked else self._close)

    def _enlarge(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Map change")
        QVBoxLayout(dialog).addWidget(
            MapChangePreview(self._change, self._background, dialog, enlarged=True)
        )
        dialog.resize(960, 640)
        dialog.exec()
        dialog.deleteLater()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Compare side by side when there is room, otherwise one below the other."""
        self._panes.setDirection(
            QBoxLayout.Direction.LeftToRight
            if self.width() >= _SIDE_BY_SIDE
            else QBoxLayout.Direction.TopToBottom
        )
        super().resizeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        """Repaint with the colors of a new theme."""
        if event.type() == QEvent.Type.StyleChange:
            for canvas in self.canvases:
                canvas.update()
        super().changeEvent(event)

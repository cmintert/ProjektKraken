"""The steps available inside a region edit, of which one is open at a time."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Signal, Slot
from PySide6.QtWidgets import QVBoxLayout, QWidget

from src.gui.widgets.map.region_cut_controls import RegionCutControls
from src.gui.widgets.map.region_parts_controls import RegionPartsControls
from src.gui.widgets.map.region_subtool import RegionSubtool

if TYPE_CHECKING:
    from src.gui.widgets.map.map_graphics_view import MapGraphicsView


class RegionEditTools(QWidget):
    """Route map input, Enter and Escape to the open step."""

    mode_changed = Signal()

    def __init__(self, view: "MapGraphicsView", parent: QWidget) -> None:
        """Stack the cut and parts controls."""
        super().__init__(parent)
        self._target_id: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.cut = RegionCutControls(view, self)
        self.parts = RegionPartsControls(view, self)
        for step in self._steps:
            layout.addWidget(step)
            step.mode_changed.connect(self._on_mode_changed)
        self.set_target(None)

    @property
    def _steps(self) -> tuple[RegionSubtool, RegionSubtool]:
        return (self.cut, self.parts)

    @property
    def active(self) -> bool:
        """Whether a step owns the current authoring interaction."""
        return any(step.active for step in self._steps)

    @property
    def has_draft(self) -> bool:
        """Whether the open step holds unaccepted creator input."""
        return any(step.has_draft for step in self._steps)

    def set_target(self, object_id: str | None, label: str = "") -> None:
        """Offer the steps for a managed region, or hide them."""
        self._target_id = object_id
        self.cut.set_target(object_id, label)
        self.parts.set_target(object_id, label)
        self.setVisible(object_id is not None)

    def close_step(self) -> bool:
        """Discard the open step only; report whether there was one."""
        return any([step.close_step() for step in self._steps])

    def confirm_step(self) -> bool:
        """Give Enter to the open step; report whether there was one."""
        return any([step.confirm_step() for step in self._steps])

    def handle_mouse_press(self, pos: QPointF) -> bool:
        """Give a map click to the open step."""
        return any([step.handle_mouse_press(pos) for step in self._steps])

    def rebind_preview(self) -> None:
        """Restore the open step after the target scene item is rebuilt."""
        self.cut.rebind_preview()
        self.parts.rebind_preview()

    def restyle(self) -> None:
        """Refresh both steps after a theme switch."""
        self.cut.restyle()
        self.parts.restyle()

    @Slot()
    def _on_mode_changed(self) -> None:
        self.cut.setVisible(self._target_id is not None and not self.parts.active)
        self.parts.set_suspended(self.cut.active)
        self.mode_changed.emit()

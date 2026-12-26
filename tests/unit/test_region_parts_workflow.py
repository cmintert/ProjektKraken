"""Creating and editing multipart regions in the real map widget."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QKeyEvent, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from src.app.coordinators.feature_geometry_coordinator import (
    FeatureGeometryCoordinator,
)
from src.commands.base_command import CommandResult
from src.core.map import Map
from src.core.marker import Marker
from src.core.region_geometry import RegionPolygon
from src.core.region_multipart import RegionGeometry
from src.core.theme_manager import ThemeManager
from src.gui.utils.action_label_metrics import action_label_geometry
from src.gui.widgets.map_widget import MapWidget
from tests.unit.test_feature_geometry_coordinator import _marker_snapshot, _Window

pytestmark = pytest.mark.ci_fast

SIZE = 600
THEMES = list(json.loads(Path("themes.json").read_text()))


def _box(x0, y0, x1, y1, *holes):
    outer = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    return RegionPolygon(outer, tuple(hole.outer for hole in holes))


WEST = _box(0.1, 0.1, 0.3, 0.9)
EAST = _box(0.7, 0.1, 0.9, 0.9)
LAKE = _box(0.2, 0.2, 0.8, 0.8)
SHORE = _box(0.1, 0.1, 0.9, 0.9, LAKE)
ISLAND = _box(0.4, 0.4, 0.6, 0.6)


def _geometry(*parts):
    return RegionGeometry(parts).to_geometry()


@pytest.fixture
def edit(qtbot, tmp_path, monkeypatch, init_theme_manager, db_service, qapp):
    window, widget = _Window(), MapWidget()
    widget.view.setViewport(QWidget())
    qtbot.addWidget(widget)
    window.map_widget = widget
    monkeypatch.setattr(widget, "get_selected_map_id", lambda: "map")
    widget.setFixedWidth(360)
    widget.resize(360, 1000)
    widget.show()
    widget.activateWindow()
    image = tmp_path / "map.png"
    pixmap = QPixmap(SIZE, SIZE)
    pixmap.fill(Qt.GlobalColor.white)
    assert pixmap.save(str(image))
    assert widget.view.load_map(str(image))
    widget.view._snapping_manager.enabled = False
    coordinator = FeatureGeometryCoordinator(window)
    coordinator.bind_ui()
    window.timeline.time = 1220
    db_service.insert_map(Map(id="map", name="Map", image_path=str(image)))
    commands = []
    window.command_requested.connect(commands.append)
    tools = widget.region_edit_tools

    def start(*parts):
        """Open the undated border of a saved region through its own session."""
        geometry = _geometry(*parts)
        snapshot = {
            **_marker_snapshot(),
            "label": "Realm",
            "feature_type": "region",
            "geometry": geometry,
        }
        db_service.insert_marker(Marker.from_dict(snapshot))
        widget.view.add_marker(
            "object",
            "entity",
            "Realm",
            0.15,
            0.15,
            feature_type="region",
            geometry=geometry,
        )
        coordinator.on_markers_ready("map", [snapshot])
        coordinator.on_states_ready("map", [])
        coordinator._start_session("map", "marker", snapshot, "base", {}, [])
        qapp.processEvents()

    def draw(polygon):
        for x, y in polygon.outer:
            assert tools.handle_mouse_press(QPointF(x * SIZE, y * SIZE))

    def press(button):
        assert button.isVisible() and button.isEnabled(), button.text()
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
        qapp.processEvents()

    def key(which):
        qtbot.keyClick(widget.view, which)
        qapp.processEvents()

    def enter(control):
        """Press Enter where the keyboard focus really is."""
        assert control.isVisible() and control.isEnabled()
        control.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.waitUntil(control.hasFocus)
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
        qapp.processEvents()

    def choose(text):
        index = tools.parts.pieces.findText(text)
        assert index >= 0, text
        tools.parts.pieces.setCurrentIndex(index)

    def confirm():
        key(Qt.Key.Key_Return)
        assert len(commands) == 1
        return commands[0]

    return SimpleNamespace(
        qtbot=qtbot,
        window=window,
        widget=widget,
        coordinator=coordinator,
        commands=commands,
        tools=tools,
        parts=tools.parts,
        cut=tools.cut,
        db=db_service,
        start=start,
        draw=draw,
        press=press,
        key=key,
        enter=enter,
        choose=choose,
        confirm=confirm,
        working=lambda: coordinator._session["working_geometry"],
        stored=lambda: db_service.get_marker("marker").geometry,
    )


def _assert_one_undo_step(edit, command, before, after):
    assert command.execute(edit.db).success
    assert edit.stored() == after
    assert command.undo(edit.db).success
    assert edit.stored() == before
    assert command.execute(edit.db).success
    assert edit.stored() == after


def test_add_part_is_one_undoable_edit(edit):
    edit.start(WEST)
    parts = edit.parts
    assert parts.disclosure.text() == "Parts and holes: 1 part"
    assert not parts.disclosure.isChecked() and not parts.add.isVisible()

    parts.disclosure.setFocus()
    edit.qtbot.keyClick(parts.disclosure, Qt.Key.Key_Return)
    assert parts.add.isVisible() and not edit.commands
    parts.add.setFocus()
    edit.qtbot.keyClick(parts.add, Qt.Key.Key_Return)
    assert parts.active and not edit.commands
    assert not edit.cut.isVisible()
    assert not edit.widget.is_active_map_session_valid()
    assert not parts.use.isEnabled() and "three points" in parts.use.toolTip()
    assert not any(
        h.isVisible() for h in edit.widget.view._vertex_editor._vertex_handles
    )

    edit.draw(EAST)
    edit.key(Qt.Key.Key_Return)
    assert not parts.active and not edit.commands
    assert edit.cut.isVisible()
    assert edit.working() == _geometry(WEST, EAST)
    assert parts.disclosure.text() == "Parts and holes: 2 parts"
    assert len(edit.widget.view._vertex_editor._vertex_handles) == 8
    _assert_one_undo_step(edit, edit.confirm(), _geometry(WEST), _geometry(WEST, EAST))


def test_confirm_and_cancel_stay_in_view_when_the_strip_grows(edit, qapp):
    edit.start(WEST)
    bar = edit.widget.map_edit_action_bar
    for expanded in (True, False, True):
        edit.parts.disclosure.setChecked(expanded)
        qapp.processEvents()
        assert bar.isVisible()
        assert 0 <= bar.y() <= edit.widget.view.height() - bar.height()


def test_enter_on_cut_this_region_opens_the_cut(edit):
    edit.start(WEST)
    edit.enter(edit.cut.start)
    assert edit.cut.active
    assert not edit.commands


def test_enter_on_cancel_cut_discards_the_split(edit):
    edit.start(_box(0.1, 0.1, 0.9, 0.9))
    before = edit.working()
    edit.enter(edit.cut.start)
    edit.enter(edit.cut.draw)
    edit.draw(_box(0.4, 0.05, 0.6, 0.95))
    edit.enter(edit.cut.preview)
    assert edit.cut.use.isEnabled()
    edit.enter(edit.cut.cancel)
    assert not edit.cut.active
    assert edit.working() == before
    assert edit.widget.active_map_session_mode() == "vertices"
    assert not edit.commands


def test_enter_on_the_piece_picker_opens_its_list(edit, qapp):
    edit.start(WEST, EAST)
    pieces = edit.parts.pieces
    edit.enter(pieces)
    assert pieces.view().isVisible()
    pieces.hidePopup()
    qapp.processEvents()
    assert edit.widget.active_map_session_mode() == "vertices"
    assert not edit.commands


def test_enter_on_cancel_discards_the_whole_edit(edit):
    edit.start(WEST, EAST)
    edit.choose("Part 2")
    edit.enter(edit.parts.remove_part)
    assert edit.working() == _geometry(WEST)
    edit.enter(edit.widget.btn_cancel_map_edit)
    assert edit.widget.active_map_session_mode() is None
    assert edit.coordinator._session is None
    assert not edit.commands
    assert edit.stored() == _geometry(WEST, EAST)


def test_enter_on_confirm_saves_once(edit):
    edit.start(WEST, EAST)
    edit.enter(edit.widget.btn_confirm_map_edit)
    assert len(edit.commands) == 1


def test_enter_outside_the_edit_controls_never_saves(edit):
    edit.start(WEST, EAST)
    edit.enter(edit.widget.map_selector)
    edit.widget.map_selector.hidePopup()
    assert edit.widget.active_map_session_mode() == "vertices"
    assert not edit.commands


def test_holding_enter_does_not_run_on_into_another_step(edit, qapp):
    edit.start(WEST)
    edit.enter(edit.cut.start)
    for receiver in (edit.cut.draw, edit.widget.view):
        qapp.sendEvent(
            receiver,
            QKeyEvent(
                QKeyEvent.Type.KeyPress,
                Qt.Key.Key_Return,
                Qt.KeyboardModifier.NoModifier,
                "",
                True,
            ),
        )
    assert edit.cut._mode == "choose"
    assert not edit.commands


def test_escape_leaves_the_innermost_step_first(edit):
    edit.start(WEST)
    edit.parts.disclosure.setChecked(True)
    edit.press(edit.parts.add)
    edit.draw(EAST)
    assert edit.coordinator.edit_status()["dirty"]
    assert not edit.coordinator.edit_status()["can_apply"]

    edit.key(Qt.Key.Key_Escape)
    assert not edit.parts.active
    assert edit.coordinator.is_active
    assert edit.working() == _geometry(WEST)
    assert all(h.isVisible() for h in edit.widget.view._vertex_editor._vertex_handles)
    edit.key(Qt.Key.Key_Escape)
    assert not edit.coordinator.is_active
    assert not edit.commands
    assert edit.widget.view.feature_items["object"]._geometry == _geometry(WEST)


def test_rejected_part_keeps_the_drawn_outline(edit):
    edit.start(WEST)
    edit.parts.disclosure.setChecked(True)
    edit.press(edit.parts.add)
    edit.draw(RegionPolygon(((0.5, 0.5), (0.9, 0.9), (0.9, 0.5), (0.5, 0.9))))
    edit.press(edit.parts.use)
    assert edit.parts.active
    assert len(edit.parts._points) == 4
    assert "Cannot use this part" in edit.parts.message.text()
    assert edit.working() == _geometry(WEST)


def test_merge_is_disclosed_before_confirm_and_saves_the_shown_shape(edit):
    edit.start(WEST, EAST)
    assert edit.parts.disclosure.isChecked()
    edit.press(edit.parts.add)
    edit.draw(_box(0.2, 0.4, 0.5, 0.6))
    edit.press(edit.parts.use)

    assert edit.parts.notice.isVisible()
    assert edit.parts.notice.text() == (
        "Parts 1 and 3 overlap or share a border and will merge, leaving 2 parts."
    )
    shown = edit.parts._merged
    assert edit.parts._merge_overlay is not None
    assert len(edit.working()["polygons"]) == 3
    # Closing the disclosure must not hide what Confirm will do.
    edit.parts.disclosure.setChecked(False)
    assert edit.parts.notice.isVisible()
    _assert_one_undo_step(edit, edit.confirm(), _geometry(WEST, EAST), shown)
    assert RegionGeometry.from_geometry(shown).parts[1] == EAST


def test_dragging_a_vertex_updates_merge_notice_and_errors(edit):
    edit.start(WEST, EAST)
    view = edit.widget.view
    view.fitInView(view.pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
    edit.choose("Part 2")

    def drag(start, end):
        points = [
            view.mapFromScene(QPointF(x * SIZE, y * SIZE)) for x, y in (start, end)
        ]
        target = view.viewport()
        edit.qtbot.mousePress(target, Qt.MouseButton.LeftButton, pos=points[0])
        edit.qtbot.mouseMove(target, points[0] + QPoint(1, 1))
        edit.qtbot.mouseMove(target, points[1])
        edit.qtbot.mouseRelease(target, Qt.MouseButton.LeftButton, pos=points[1])

    # The chosen part is highlighted; its vertices must stay draggable.
    drag((0.7, 0.1), (0.2, 0.5))
    moved = edit.working()["polygons"][1]["outer"][0]
    assert moved["x"] == pytest.approx(0.2, abs=0.01)
    assert "Parts 1 and 2" in edit.parts.notice.text()
    assert edit.widget.is_active_map_session_valid()

    drag((moved["x"], moved["y"]), (0.95, 0.5))
    assert not edit.parts.notice.isVisible()
    assert "Part 2" in edit.widget.geometry_draft_feedback.text()
    assert not edit.widget.is_active_map_session_valid()


def test_remove_part_but_never_the_last_one(edit):
    edit.start(WEST, EAST)
    parts = edit.parts
    assert not parts.remove_part.isEnabled()
    assert parts.remove_part.toolTip() == "Choose a part first."
    edit.choose("Part 1")
    assert parts._overlay is not None
    assert not parts.remove_hole.isEnabled()
    edit.press(parts.remove_part)
    assert parts.pieces.hasFocus()
    assert edit.working() == _geometry(EAST)
    assert parts.disclosure.text() == "Parts and holes: 1 part"

    edit.choose("Part 1")
    assert not parts.remove_part.isEnabled()
    assert parts.remove_part.toolTip() == "A region needs at least one part."
    _assert_one_undo_step(edit, edit.confirm(), _geometry(WEST, EAST), _geometry(EAST))


def test_filling_a_hole_discloses_that_its_island_merges(edit):
    edit.start(SHORE, ISLAND)
    assert edit.parts.disclosure.text() == "Parts and holes: 2 parts, 1 hole"
    assert len(edit.widget.view._vertex_editor._vertex_handles) == 12
    edit.choose("Part 1, hole 1")
    assert not edit.parts.remove_part.isEnabled()
    edit.press(edit.parts.remove_hole)
    assert "leaving 1 part." in edit.parts.notice.text()
    command = edit.confirm()
    assert command.execute(edit.db).success
    assert RegionPolygon.from_geometry(edit.stored()).area == pytest.approx(0.64)


def test_splitting_cut_can_be_used_and_undone(edit):
    whole = _box(0.1, 0.1, 0.9, 0.9)
    edit.start(whole)
    edit.press(edit.cut.start)
    assert not edit.parts.disclosure.isVisible()
    edit.press(edit.cut.draw)
    edit.draw(_box(0.4, 0.05, 0.6, 0.95))
    edit.press(edit.cut.preview)
    assert "The region will have 2 separate parts. Use cut" in edit.cut.message.text()
    assert edit.cut.use.isEnabled() and edit.cut.use.hasFocus()
    edit.press(edit.cut.use)
    assert edit.parts.disclosure.isChecked()
    after = edit.working()
    assert len(after["polygons"]) == 2
    _assert_one_undo_step(edit, edit.confirm(), _geometry(whole), after)


def test_cut_of_a_multipart_region_keeps_the_untouched_part(edit):
    edit.start(WEST, EAST)
    edit.press(edit.cut.start)
    edit.press(edit.cut.draw)
    edit.draw(_box(0.75, 0.3, 0.85, 0.7))
    edit.press(edit.cut.preview)
    edit.press(edit.cut.use)
    first, second = RegionGeometry.from_geometry(edit.working()).parts
    assert first == WEST and len(second.holes) == 1


def test_cut_states_a_pending_merge_that_it_makes_final(edit):
    edit.start(WEST, _box(0.2, 0.4, 0.5, 0.6), EAST)
    edit.press(edit.cut.start)
    edit.press(edit.cut.draw)
    edit.draw(_box(0.75, 0.3, 0.85, 0.7))
    edit.press(edit.cut.preview)
    assert "Parts 1 and 2 overlap" in edit.cut.message.text()
    edit.press(edit.cut.use)
    assert len(edit.working()["polygons"]) == 2


def test_failed_save_keeps_the_unmerged_draft_and_disables_steps_meanwhile(edit):
    edit.start(WEST, EAST)
    edit.press(edit.parts.add)
    edit.draw(_box(0.2, 0.4, 0.5, 0.6))
    edit.press(edit.parts.use)
    draft = edit.working()
    command = edit.confirm()
    assert not edit.parts.add.isEnabled()
    result = CommandResult(False, "Write failed")
    result.data["command_id"] = command.command_id
    edit.coordinator.on_command_finished(result)
    assert edit.parts.add.isEnabled()
    assert edit.working() == draft
    assert edit.parts.notice.isVisible()


def test_changed_elsewhere_closes_the_steps_and_keeps_the_draft(edit):
    edit.start(WEST, EAST)
    edit.choose("Part 1")
    edit.press(edit.parts.remove_part)
    changed = {**edit.db.get_marker("marker").to_dict(), "x": 0.5}
    edit.coordinator.on_markers_ready("map", [changed])
    assert not edit.tools.isVisible()
    assert edit.parts._overlay is None
    assert edit.working() == _geometry(EAST)


@pytest.mark.parametrize("theme", THEMES)
def test_every_step_fits_a_narrow_pane_in_each_theme(edit, theme, qapp):
    manager = ThemeManager()
    manager.apply_theme(qapp, Path("src/resources/main.qss").read_text())
    manager.set_theme(theme, qapp, persist=False)
    font = Path("C:/Windows/Fonts/segoeui.ttf")
    if font.exists():
        QFontDatabase.addApplicationFont(str(font))
        qapp.setFont(QFont("Segoe UI", 10))
    edit.start(SHORE, ISLAND)
    parts = edit.parts
    evidence = os.environ.get("KRT282_EVIDENCE_DIR")

    def check(name, *buttons):
        qapp.processEvents()
        for button in buttons:
            assert button.isVisible(), button.text()
            assert action_label_geometry(button).fits, button.text()
            assert parts.rect().contains(button.geometry()), button.text()
        if evidence:
            output = Path(evidence)
            output.mkdir(parents=True, exist_ok=True)
            assert edit.widget.grab().save(str(output / f"{theme}-360-{name}.png"))

    browsing = (parts.disclosure, parts.add, parts.remove_part, parts.remove_hole)
    edit.choose("Part 1, hole 1")
    check("piece", *browsing)
    edit.press(parts.remove_hole)
    check("merge", *browsing)
    assert parts.rect().contains(parts.notice.geometry())
    edit.press(parts.add)
    edit.draw(_box(0.05, 0.92, 0.5, 0.98))
    check("drawing", parts.use, parts.cancel)
    # A theme change while drawing keeps the outline.
    manager.set_theme(next(t for t in THEMES if t != theme), qapp, persist=False)
    assert parts.active and len(parts._points) == 4

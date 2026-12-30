"""Exercise trace correlation with Qt input and applied widget paint events."""

import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QHBoxLayout, QListView, QWidget

from src.app.coordinators.editor_click_trace import EditorClickTrace
from src.core.entities import Entity
from src.gui.models.explorer_model import ExplorerModel
from src.performance import editor_clicks

pytestmark = pytest.mark.ci_fast


class _Explorer(QObject):
    drag_started = Signal()


class _Navigation(QObject):
    navigation_result = Signal(str, str, str)


class _Worker(QObject):
    detail_read_timing = Signal(int, str, object)


class _Context(QObject):
    click_context_started = Signal(str, str)
    click_context_finished = Signal(str, str)


class _Gallery(QObject):
    content_settled = Signal(str, str, bool)


@pytest.fixture
def session(qtbot, tmp_path):
    window = QWidget()
    qtbot.addWidget(window)
    layout = QHBoxLayout(window)
    explorer = _Explorer(window)
    view = QListView(window)
    explorer.list_widget = view
    model = QStandardItemModel(view)
    for kind, key in (("entity", "private-entity"), ("event", "private-event")):
        item = QStandardItem("private name")
        item.setData(kind, ExplorerModel.ItemTypeRole)
        item.setData(key, ExplorerModel.ItemIdRole)
        model.appendRow(item)
    view.setModel(model)
    layout.addWidget(view)
    window.unified_list = explorer
    navigation = _Navigation(window)
    window.navigation_coordinator = navigation
    window.worker = _Worker(window)
    context = _Context(window)
    window.app_coordinator = SimpleNamespace(authoring_context=context)
    for kind in ("event", "entity"):
        editor = QWidget(window)
        layout.addWidget(editor)
        inspector = QHBoxLayout(editor)
        editor.tab_details = QWidget(editor)
        editor.tab_context = QWidget(editor)
        editor.tab_details.setMinimumSize(40, 40)
        editor.tab_context.setMinimumSize(40, 40)
        inspector.addWidget(editor.tab_details)
        inspector.addWidget(editor.tab_context)
        editor.tab_context.hide()
        editor.gallery = _Gallery(editor)
        setattr(editor, f"current_{kind}_id", None)
        setattr(window, f"{kind}_editor", editor)
    window.resize(800, 400)
    window.show()
    qtbot.waitUntil(lambda: view.isVisible())
    path = tmp_path / "editor-clicks.jsonl"
    trace = EditorClickTrace(window, path)
    results = []
    trace.finished.connect(results.append)
    return window, view, model, trace, context, results, path


def test_context_probe_waits_for_selected_entity_after_first_paint(
    session, monkeypatch
):
    window, _, _, _, context, _, _ = session
    monkeypatch.setattr(editor_clicks, "PROBE_WAIT_MS", 1000)
    window.entity_editor.current_entity_id = "current"
    section = window.entity_editor.tab_context
    results = {}

    def activate():
        section.show()
        context.click_context_finished.emit("entity", "previous")
        context.click_context_finished.emit("event", "current")
        QTimer.singleShot(
            60, lambda: context.click_context_finished.emit("entity", "current")
        )

    paint = editor_clicks._first_entity_context(
        window, section, activate, results.__setitem__
    )
    assert results["explorer.click.first_context.entity.finished"] >= 40
    assert paint > 0


def test_context_probe_reports_missing_completion(session, monkeypatch):
    window, _, _, _, _, _, _ = session
    monkeypatch.setattr(editor_clicks, "PROBE_WAIT_MS", 100)
    section = window.entity_editor.tab_context
    with pytest.raises(RuntimeError, match="did not finish"):
        editor_clicks._first_entity_context(
            window, section, section.show, dict().__setitem__
        )


def _accept(qtbot, session, row, kind, key):
    window, view, model, trace, _context, _results, _path = session
    qtbot.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        pos=view.visualRect(model.index(row, 0)).center(),
    )
    trace.selection_requested(kind, key)
    trace.navigation_started(kind, key)
    window.navigation_coordinator.navigation_result.emit(kind, key, "selected")
    return trace.claim(kind, key)


def test_visible_context_and_current_record_paint_are_required(qtbot, session):
    window, _view, _model, trace, context, results, path = session
    editor = window.entity_editor
    editor.tab_context.show()
    token = _accept(qtbot, session, 0, "entity", "private-entity")
    entity = Entity(
        id="private-entity",
        name="private name",
        type="Character",
        description="private prose",
    )
    trace.details_received(token, entity, 4)
    editor.current_entity_id = entity.id
    context.click_context_started.emit("entity", entity.id)
    trace.hydrated(token)
    editor.tab_details.repaint()
    editor.tab_context.repaint()
    assert not results

    context.click_context_finished.emit("entity", entity.id)
    editor.tab_context.repaint()
    qtbot.waitUntil(lambda: len(results) == 1)
    trace.flush()
    report = path.read_text(encoding="utf-8")
    assert "private" not in report
    result = json.loads(report)
    assert result["outcome"] == "completed"
    assert result["sizes"]["relations"] == 4
    marks = result["elapsed_ms"]
    assert marks["visible_settled"] >= marks["context_applied"]
    assert marks["first_correct_paint"] >= marks["hydrated"]


def test_stale_and_failed_requests_have_separate_outcomes(qtbot, session):
    window, _view, _model, trace, _context, results, _path = session
    first = _accept(qtbot, session, 0, "entity", "private-entity")
    second = _accept(qtbot, session, 1, "event", "private-event")
    assert second != first
    trace.details_received(first, None, 0)
    assert [result["outcome"] for result in results] == ["superseded"]
    trace.details_received(second, None, 0)
    assert [result["outcome"] for result in results] == ["superseded", "failed"]
    assert window.event_editor.current_event_id is None


def test_drag_ends_trace_without_claiming_worker_request(qtbot, session):
    window, view, model, trace, _context, results, _path = session
    position = view.visualRect(model.index(0, 0)).center()
    qtbot.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=position)
    try:
        window.unified_list.drag_started.emit()
        assert trace.claim("entity", "private-entity") == 0
        assert [result["outcome"] for result in results] == ["drag_cancelled"]
    finally:
        # Qt keeps the button held process-wide, which suppresses later hover.
        qtbot.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=position)

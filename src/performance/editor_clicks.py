"""Drive the real Explorer and inspector surfaces in the isolated probe."""

from __future__ import annotations

from time import perf_counter_ns
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QEvent,
    QEventLoop,
    QModelIndex,
    QObject,
    QSignalBlocker,
    Qt,
    QTimer,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from src.app.coordinators.editor_click_trace import EditorClickTrace
    from src.app.main_window import MainWindow
    from src.core.entities import Entity
    from src.core.events import Event
    from src.gui.widgets.unified_list import DraggableListView

_TARGETS_PER_KIND = 2
_STARTUP_QUIET_NS = 500_000_000
# A full fixture may still be rebuilding the Timeline after startup_completed.
PROBE_WAIT_MS = 300_000


class _TabPaint(QObject):
    def __init__(self, section: QWidget, finish: Callable[[], None]) -> None:
        super().__init__()
        self.section = section
        self.finish = finish

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.Paint
            and isinstance(watched, QWidget)
            and (watched is self.section or self.section.isAncestorOf(watched))
            and watched.isVisible()
        ):
            self.finish()
        return False


def _wait(action: Callable[[], None], loop: QEventLoop, timeout_ms: int) -> None:
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    timeout.start(timeout_ms)
    action()
    loop.exec()


def run_editor_clicks(
    window: MainWindow,
    scenario: str,
    repetitions: int,
    record: Callable[[str, float], None],
) -> None:
    """Measure one fresh selection or matched warm transitions."""
    explorer = window.unified_list
    trace = window.navigation_coordinator.click_trace
    if trace is None:
        raise RuntimeError("Explorer click trace was not installed")
    if scenario not in {"event", "entity"}:
        _wait_for_warm_start(window)
    window.workspace.show_panel("project")
    stress = scenario == "entity-stress"
    data = window.data_coordinator
    targets = {
        "event": _benchmark_targets(data.cached_events),
        "entity": _benchmark_targets(data.cached_entities, stress=stress),
    }
    if any(not ids for ids in targets.values()):
        raise RuntimeError("The Explorer benchmark requires an Event and an Entity")

    def target_row(kind: str, index: int) -> QModelIndex:
        navigation = window.navigation_coordinator
        item_id = targets[kind][index]
        if (
            len(targets[kind]) == _TARGETS_PER_KIND
            and navigation.selected_type == kind
            and navigation.selected_id == item_id
        ):
            item_id = targets[kind][1 - index]
        source = explorer._model.find_item_index(kind, item_id)
        if source is None:
            raise RuntimeError(f"No Explorer row for {kind}")
        return explorer._proxy_model.mapFromSource(source)

    def click(kind: str, index: int, label: str) -> None:
        QApplication.processEvents()
        row = target_row(kind, index)
        result = _click_row(explorer.list_widget, row, trace)
        if result.get("outcome") != "completed":
            raise RuntimeError(
                f"{label} did not settle: {result.get('outcome', 'no trace')}; "
                f"marks={list(result.get('elapsed_ms', {}))}"
            )
        _record_click(label, result["elapsed_ms"], record)

    if scenario in targets:
        click(scenario, 0, f"first_open.{scenario}")
        _measure_first_tabs(window, scenario, record)
        return

    if stress:
        click("entity", 1, "warmup.entity")
        for index in range(repetitions):
            click("entity", index % 2, "stress_same.entity")
        return

    _run_warm_clicks(targets, repetitions, click)


def _wait_for_warm_start(window: MainWindow) -> None:
    """Let startup commands and Timeline layouts finish before warm samples."""
    timeline = window.timeline.view
    timer = QTimer()
    timer.setInterval(100)
    loop = QEventLoop()
    idle_since: int | None = None
    ready = False

    def poll() -> None:
        nonlocal idle_since, ready
        if (
            timeline._layout_in_progress
            or timeline._pending_layout_request is not None
            or window.command_coordinator._pending_commands
        ):
            idle_since = None
            return
        now = perf_counter_ns()
        if idle_since is None:
            idle_since = now
        elif now - idle_since >= _STARTUP_QUIET_NS:
            ready = True
            loop.quit()

    timer.timeout.connect(poll)
    _wait(timer.start, loop, PROBE_WAIT_MS)
    timer.stop()
    if not ready:
        raise RuntimeError("Startup remained busy before warm Explorer clicks")


def _run_warm_clicks(
    targets: dict[str, list[str]],
    repetitions: int,
    click: Callable[[str, int, str], None],
) -> None:
    for kind in targets:
        if len(targets[kind]) < _TARGETS_PER_KIND:
            continue
        click(kind, 1, f"warmup.{kind}")
        for index in range(repetitions):
            click(kind, index % 2, f"warm_same.{kind}")
    for _ in range(repetitions):
        click("event", 0, "warm_cross.event")
        click("entity", 0, "warm_cross.entity")


def _benchmark_targets(
    records: Sequence[Event | Entity], *, stress: bool = False
) -> list[str]:
    ordered = sorted(records, key=lambda item: len(item.attributes))
    if stress and len(ordered) >= _TARGETS_PER_KIND:
        return [ordered[0].id, ordered[-1].id]
    middle = max(0, (len(ordered) - _TARGETS_PER_KIND) // 2)
    return [item.id for item in ordered[middle : middle + _TARGETS_PER_KIND]]


def _click_row(
    view: DraggableListView,
    row: QModelIndex,
    trace: EditorClickTrace,
) -> dict[str, Any]:
    if not row.isValid():
        raise RuntimeError("The target is filtered out of the Explorer")
    view.scrollTo(row)
    rect = view.visualRect(row).intersected(view.viewport().rect())
    if rect.isEmpty() or not view.isVisible():
        raise RuntimeError("The target Explorer row is outside the viewport")
    result: dict[str, Any] = {}
    loop = QEventLoop()

    def finish(value: dict[str, Any]) -> None:
        result.update(value)
        QTimer.singleShot(0, loop.quit)

    def press() -> None:
        selection = view.selectionModel()
        if selection.isSelected(row):
            with QSignalBlocker(selection):
                selection.clearSelection()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())

    trace.finished.connect(finish)
    try:
        _wait(press, loop, PROBE_WAIT_MS + 1_000)
    finally:
        trace.finished.disconnect(finish)
    return result


def _measure_first_tabs(
    window: MainWindow, scenario: str, record: Callable[[str, float], None]
) -> None:
    """Open Sheet and then the World Context split pane in the selected editor."""
    editor = window.event_editor if scenario == "event" else window.entity_editor
    prefix = f"explorer.click.first_tab.{scenario}"

    def show_sheet() -> None:
        editor.inspector.activate_section_id("sheet")

    def show_context() -> None:
        editor.inspector.open_auxiliary_below("world_context")

    record(f"{prefix}.sheet", _first_tab_paint(editor.tab_sheet, show_sheet, "sheet"))
    if scenario == "entity":
        elapsed = _first_entity_context(
            window, editor.tab_context, show_context, record
        )
    else:
        elapsed = _first_tab_paint(editor.tab_context, show_context, "world_context")
    record(f"{prefix}.world_context", elapsed)


def _first_entity_context(
    window: MainWindow,
    section: QWidget,
    activate: Callable[[], None],
    record: Callable[[str, float], None],
) -> float:
    """Measure deferred work separately from the loading surface's first paint."""
    context = window.app_coordinator.authoring_context
    expected = window.entity_editor.current_entity_id
    loop = QEventLoop()
    started = perf_counter_ns()
    finished = 0

    def applied(kind: str, item_id: str) -> None:
        nonlocal finished
        if kind == "entity" and item_id == expected and not finished:
            finished = perf_counter_ns()
            loop.quit()

    context.click_context_finished.connect(applied)
    try:
        paint = _first_tab_paint(section, activate, "world_context")
        if not finished:
            _wait(lambda: None, loop, PROBE_WAIT_MS)
    finally:
        context.click_context_finished.disconnect(applied)
    if not finished:
        raise RuntimeError("Entity World Context did not finish")
    record("explorer.click.first_context.entity.finished", (finished - started) / 1e6)
    return paint


def _first_tab_paint(
    section: QWidget, activate: Callable[[], None], name: str
) -> float:
    app = QApplication.instance()
    if app is None:
        raise RuntimeError("Tab probe requires a QApplication")
    loop = QEventLoop()
    started = perf_counter_ns()
    painted = 0

    def finish() -> None:
        nonlocal painted
        if not painted:
            painted = perf_counter_ns()
            QTimer.singleShot(0, loop.quit)

    observer = _TabPaint(section, finish)
    app.installEventFilter(observer)
    try:

        def show() -> None:
            activate()
            if not section.isVisible():
                raise RuntimeError(f"Inspector tab {name} is not visible after opening")

        _wait(show, loop, PROBE_WAIT_MS)
    finally:
        app.removeEventFilter(observer)
    if not painted:
        raise RuntimeError(f"Inspector tab {name} did not paint")
    return (painted - started) / 1_000_000


def _record_click(
    label: str, marks: dict[str, float], record: Callable[[str, float], None]
) -> None:
    prefix = f"explorer.click.{label}"
    for milestone in ("first_correct_paint", "ready_to_edit", "visible_settled"):
        record(f"{prefix}.{milestone}", marks[milestone])
    phases = {
        "selection_delay": ("selection_requested", "navigation_started"),
        "navigation": ("navigation_started", "worker_queued"),
        "draft_guard": ("navigation_started", "active_item_started"),
        "explorer_sync": ("active_item_started", "navigation_accepted"),
        "worker_queue": ("worker_queued", "worker_started"),
        "snapshot": ("worker_started", "snapshot_finished"),
        "delivery": ("snapshot_finished", "details_received"),
        "hydrate": ("details_received", "hydrated"),
        "layout_and_paint": ("hydrated", "first_correct_paint"),
        "context": ("context_scheduled", "context_applied"),
        "temporal_state": ("temporal_state_scheduled", "temporal_state_applied"),
        "gallery": ("gallery_scheduled", "gallery_applied"),
    }
    for phase, (start, end) in phases.items():
        if start in marks and end in marks:
            record(f"{prefix}.{phase}", marks[end] - marks[start])

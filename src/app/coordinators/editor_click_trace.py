"""Opt-in, local timing for Explorer navigation and editor rendering."""

from __future__ import annotations

import json
import logging
from collections import deque
from dataclasses import dataclass, field
from itertools import count
from time import perf_counter_ns
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from src.gui.models.explorer_model import ExplorerModel

if TYPE_CHECKING:
    from pathlib import Path

    from src.app.main_window import MainWindow
    from src.gui.widgets.entity_editor import EntityEditorWidget
    from src.gui.widgets.event_editor import EventEditorWidget

logger = logging.getLogger(__name__)
_TIMEOUT_MS = 15_000
_TABS = {
    "overview": "tab_details",
    "context": "tab_context",
    "tags": "tab_tags",
    "connections": "tab_relations",
    "media": "tab_gallery",
    "fields": "tab_attributes",
    "sheet": "tab_sheet",
}
_ASYNC_TABS = {
    "context": {"context"},
    "gallery": {"media"},
    "temporal_state": {"overview", "fields", "sheet"},
}


@dataclass
class _Click:
    token: int
    kind: str
    item_id: str
    started: int
    marks: dict[str, float] = field(default_factory=dict)
    sizes: dict[str, int] = field(default_factory=dict)
    tabs: tuple[str, ...] = ()
    painted: set[str] = field(default_factory=set)
    pending: set[str] = field(default_factory=set)
    awaiting_repaint: set[str] = field(default_factory=set)
    dispatched: bool = False
    settlement_scheduled: bool = False

    def mark(self, phase: str, stamp: int | None = None) -> None:
        self.marks[phase] = ((stamp or perf_counter_ns()) - self.started) / 1_000_000


class EditorClickTrace(QObject):
    """Observe the regular input and paint path without requesting repaints."""

    finished = Signal(dict)

    def __init__(
        self,
        window: MainWindow,
        path: Path | None = None,
        *,
        timeout_ms: int = _TIMEOUT_MS,
    ) -> None:
        """Bind timing and paint observers for one application session."""
        super().__init__(window)
        self._window = window
        self._view = window.unified_list.list_widget
        self._viewport = self._view.viewport()
        self._path = path
        self._session = uuid4().hex
        self._tokens = count(1)
        self._click: _Click | None = None
        self._rows: deque[dict] = deque(maxlen=256)
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.setInterval(timeout_ms)
        self._watchdog.timeout.connect(lambda: self._finish("timed_out"))
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self.flush)
        window.unified_list.drag_started.connect(self._cancel_drag)
        window.navigation_coordinator.navigation_result.connect(self._navigation_result)
        window.worker.detail_read_timing.connect(
            self._worker_timing, Qt.ConnectionType.QueuedConnection
        )
        context = window.app_coordinator.authoring_context
        context.click_context_started.connect(self._context_started)
        context.click_context_finished.connect(self._context_finished)
        for kind in ("event", "entity"):
            editor = self._editor(kind)
            editor.gallery.content_settled.connect(self._gallery_finished)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            app.aboutToQuit.connect(self._shutdown)

    def _editor(self, kind: str) -> EventEditorWidget | EntityEditorWidget:
        return (
            self._window.event_editor if kind == "event" else self._window.entity_editor
        )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Observe row presses and paint delivery for the active editor."""
        if watched is self._viewport and isinstance(event, QMouseEvent):
            if event.type() == QEvent.Type.MouseButtonPress:
                self._press(event)
            elif event.type() == QEvent.Type.MouseButtonRelease:
                click = self._click
                if (
                    click is not None
                    and event.button() == Qt.MouseButton.LeftButton
                    and "release" not in click.marks
                ):
                    click.mark("release")
                    token = click.token
                    QTimer.singleShot(0, lambda: self._unselected_release(token))
        elif event.type() == QEvent.Type.Paint and isinstance(watched, QWidget):
            click = self._click
            if click is not None and "hydrated" in click.marks:
                self._observe_paint(click, watched)
        return False

    def _press(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or event.modifiers():
            return
        index = self._view.indexAt(event.position().toPoint())
        kind = index.data(ExplorerModel.ItemTypeRole)
        item_id = index.data(ExplorerModel.ItemIdRole)
        if kind not in {"event", "entity"} or not item_id:
            return
        self._finish("superseded")
        self._click = _Click(next(self._tokens), kind, item_id, perf_counter_ns())
        self._watchdog.start()

    def selection_requested(self, kind: str, item_id: str) -> None:
        """Associate the press with an actual Explorer selection change."""
        click = self._matching(kind, item_id)
        if click is not None:
            click.mark("selection_requested")

    def navigation_started(self, kind: str, item_id: str) -> None:
        """Measure selection delay and start the draft-guard interval."""
        click = self._matching(kind, item_id)
        if (
            click is not None
            and "selection_requested" in click.marks
            and "navigation_started" not in click.marks
        ):
            click.mark("navigation_started")

    def claim(self, kind: str, item_id: str) -> int:
        """Return the token exactly once, for the accepted navigation load."""
        click = self._matching(kind, item_id)
        if (
            click is None
            or click.dispatched
            or "navigation_accepted" not in click.marks
        ):
            return 0
        click.dispatched = True
        click.mark("worker_queued")
        return click.token

    def navigation_phase(self, kind: str, item_id: str, phase: str) -> None:
        """Time synchronous work inside an accepted Explorer navigation."""
        click = self._matching(kind, item_id)
        if click is not None and "navigation_started" in click.marks:
            click.mark(phase)

    def details_received(self, token: int, item: object, relations: int) -> None:
        """Mark queued delivery and record only aggregate snapshot sizes."""
        click = self._by_token(token)
        if click is None:
            return
        click.mark("details_received")
        if item is None:
            self._finish("failed")
            return
        click.sizes = {
            "relations": relations,
            "attributes": len(getattr(item, "attributes", {})),
            "description_chars": len(getattr(item, "description", "") or ""),
        }

    def hydrated(self, token: int) -> None:
        """Arm paint observation only after the accepted editor load returns."""
        click = self._by_token(token)
        if click is None:
            return
        editor = self._editor(click.kind)
        click.mark("hydrated")
        click.tabs = tuple(
            name
            for name, attribute in _TABS.items()
            if (tab := getattr(editor, attribute, None)) is not None and tab.isVisible()
        )
        click.pending = {
            job for job in click.pending if _ASYNC_TABS[job].intersection(click.tabs)
        }
        click.awaiting_repaint.intersection_update(click.tabs)

    def _observe_paint(self, click: _Click, widget: QWidget) -> None:
        if not widget.isVisible():
            return
        editor = self._editor(click.kind)
        if not editor.isAncestorOf(widget):
            return
        if getattr(editor, f"current_{click.kind}_id") != click.item_id:
            self._finish("superseded")
            return
        observed = {
            name
            for name in click.tabs
            if self._contains_paint(getattr(editor, _TABS[name]), widget)
        }
        if not observed:
            return
        if "first_correct_paint" not in click.marks:
            click.mark("first_correct_paint")
        if "ready_to_edit" not in click.marks and "temporal_state" not in click.pending:
            click.mark("ready_to_edit")
        click.painted.update(observed)
        click.awaiting_repaint.difference_update(observed)
        self._schedule_settlement(click)

    @staticmethod
    def _contains_paint(section: QWidget, widget: QWidget) -> bool:
        return section is widget or section.isAncestorOf(widget)

    def _schedule_settlement(self, click: _Click) -> None:
        if (
            not click.settlement_scheduled
            and click.tabs
            and not click.pending
            and not click.awaiting_repaint
            and click.painted.issuperset(click.tabs)
        ):
            click.settlement_scheduled = True
            QTimer.singleShot(0, lambda: self._settle(click.token))

    def _settle(self, token: int) -> None:
        click = self._by_token(token)
        if click is not None:
            click.settlement_scheduled = False
            if not click.pending and not click.awaiting_repaint:
                click.mark("visible_settled")
                self._finish("completed")

    @Slot(str, str, str)
    def _navigation_result(self, kind: str, item_id: str, result: str) -> None:
        click = self._matching(kind, item_id)
        if click is None:
            if result == "selected":
                self._finish("superseded")
            return
        if "navigation_started" not in click.marks:
            return
        if result == "selected":
            click.mark("navigation_accepted")
        elif result == "deferred":
            click.mark("waiting_for_save")
        elif result == "cancelled":
            self._finish("cancelled")

    @Slot(int, str, object)
    def _worker_timing(self, token: int, phase: str, stamp: int) -> None:
        click = self._by_token(token)
        if click is not None:
            click.mark(phase, stamp)

    @Slot(str, str)
    def _context_started(self, kind: str, item_id: str) -> None:
        click = self._matching(kind, item_id)
        self._async_started(click, "context")

    @Slot(str, str)
    def _context_finished(self, kind: str, item_id: str) -> None:
        self._async_finished(kind, item_id, "context")

    @Slot(str, str, bool)
    def _gallery_finished(self, kind: str, item_id: str, changed: bool) -> None:
        self._async_finished(kind, item_id, "gallery", repaint=changed)

    def _async_finished(
        self, kind: str, item_id: str, tab: str, *, repaint: bool = True
    ) -> None:
        click = self._matching(kind, item_id)
        if click is not None and tab in click.pending:
            click.mark(f"{tab}_applied")
            click.pending.remove(tab)
            if repaint:
                click.awaiting_repaint.update(_ASYNC_TABS[tab].intersection(click.tabs))
            self._schedule_settlement(click)

    def gallery_requested(self, token: int) -> None:
        """Wait for the gallery if it is visible after hydration."""
        self._async_started(self._by_token(token), "gallery")

    def temporal_state_requested(self, item_id: str) -> None:
        """Wait for the Entity's applied playhead projection on editing tabs."""
        self._async_started(self._matching("entity", item_id), "temporal_state")

    def temporal_state_applied(self, item_id: str) -> None:
        """Observe the accepted projection after the editor applies it."""
        self._async_finished("entity", item_id, "temporal_state")

    def _async_started(self, click: _Click | None, job: str) -> None:
        if click is None or "details_received" not in click.marks:
            return
        click.mark(f"{job}_scheduled")
        if "hydrated" not in click.marks or _ASYNC_TABS[job].intersection(click.tabs):
            click.pending.add(job)

    def _matching(self, kind: str, item_id: str) -> _Click | None:
        click = self._click
        return (
            click
            if click is not None and (click.kind, click.item_id) == (kind, item_id)
            else None
        )

    def _by_token(self, token: int) -> _Click | None:
        click = self._click
        return click if click is not None and click.token == token else None

    @Slot()
    def _cancel_drag(self) -> None:
        self._finish("drag_cancelled")

    def _unselected_release(self, token: int) -> None:
        click = self._by_token(token)
        if click is not None and "selection_requested" not in click.marks:
            self._finish("selection_unchanged")

    def no_change(self, kind: str, item_id: str) -> None:
        """Close a click on an already active record."""
        if self._matching(kind, item_id) is not None:
            self._finish("already_active")

    def pointer_cancelled(self, kind: str, item_id: str) -> None:
        """Close a press that ended outside its original row."""
        if self._matching(kind, item_id) is not None:
            self._finish("cancelled")

    def _finish(self, outcome: str) -> None:
        click = self._click
        if click is None:
            return
        self._click = None
        self._watchdog.stop()
        row = {
            "session": self._session,
            "click": click.token,
            "kind": click.kind,
            "outcome": outcome,
            "tabs": click.tabs,
            "elapsed_ms": click.marks,
            "sizes": click.sizes,
        }
        self.finished.emit(row)
        if self._path is not None:
            self._rows.append(row)
            if not self._flush_timer.isActive():
                self._flush_timer.start(1000)

    @Slot()
    def flush(self) -> None:
        """Append bounded batches outside the measured paint path."""
        if not self._rows or self._path is None:
            return
        try:
            with self._path.open("a", encoding="utf-8") as stream:
                stream.writelines(json.dumps(row) + "\n" for row in self._rows)
        except OSError:
            logger.exception("Could not write Explorer timing trace")
        finally:
            self._rows.clear()

    @Slot()
    def _shutdown(self) -> None:
        self._finish("session_ended")
        self.flush()

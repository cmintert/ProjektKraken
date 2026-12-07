"""A fixed-height, keyboard-accessible strip of calculated Event occurrences."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QMenu, QWidget
from shiboken6 import isValid

from src.core.events import Event
from src.gui.utils.help_context import declare_inspection
from src.gui.utils.style_helper import StyleHelper
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.timeline.event_item import EventItem
from src.gui.widgets.timeline.occurrence_marker import OccurrenceMarker, marker_bounds
from src.gui.widgets.timeline_ruler import TickLevel
from src.services.recurrence_presentation_service import (
    RecurrenceProjection,
    format_occurrence,
    project_recurrence,
)

if TYPE_CHECKING:
    from src.core.calendar import CalendarConverter
    from src.gui.widgets.timeline.timeline_view import TimelineView


_MORE_OCCURRENCES = "More occurrences…"


@dataclass(frozen=True)
class _ViewportQuery:
    generation: int
    converter: CalendarConverter | None
    start: float
    end: float
    step: float
    year_or_closer: bool

    def project(self, event: Event, cursor: int | None = None) -> RecurrenceProjection:
        return project_recurrence(
            event,
            self.converter,
            self.start,
            self.end,
            self.step,
            cursor,
            year_or_closer=self.year_or_closer,
        )


@dataclass(frozen=True)
class _MenuSession:
    marker: OccurrenceMarker
    query: _ViewportQuery


class RecurrenceStrip(QWidget):
    """Render prepared viewport pages; marker interaction never changes dates."""

    event_selected = Signal(str)
    HEIGHT = 40

    def __init__(self, view: TimelineView) -> None:
        """Observe viewport changes and coalesce projection outside paint calls."""
        super().__init__(view.viewport())
        self.setObjectName("RecurrenceStrip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.view = view
        self.events: tuple[Event, ...] = ()
        self.projections: tuple[RecurrenceProjection, ...] = ()
        self._buttons: list[OccurrenceMarker] = []
        self._selected_id: str | None = None
        self._generation = 0
        self._menu: QMenu | None = None
        self._menu_session: _MenuSession | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self.refresh)
        self.view.viewport().installEventFilter(self)
        self.view.horizontalScrollBar().valueChanged.connect(self.schedule)
        self.setAccessibleName("Recurring Events")
        declare_inspection(
            self, "timeline-repeats|event.recurrence|help-timeline-repeats"
        )
        connect_theme(self, self._theme_changed)
        self._theme_changed()
        self.hide()

    def _theme_changed(self, *_args: object) -> None:
        self.setStyleSheet(StyleHelper.get_recurrence_strip_style())
        self.schedule()

    def set_events(self, events: tuple[Event, ...]) -> None:
        """Replace the filtered source snapshot, including unresolved schedules."""
        self.events = events
        self._invalidate_menus()
        self.schedule()

    def set_selected_event(self, event_id: str | None) -> None:
        """Reflect accepted selection without moving time or opening the editor."""
        self._selected_id = event_id
        for button in self._buttons:
            button.setChecked(
                event_id is not None and button.property("sourceEventId") == event_id
            )

    def schedule(self, *_args: object) -> None:
        """Coalesce pan/zoom/data invalidation; no evaluation runs during paint."""
        if self.events and not self._timer.isActive():
            self._timer.start()
        elif not self.events:
            self.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Observe viewport geometry and wheel changes without consuming input."""
        if event.type() in {QEvent.Type.Resize, QEvent.Type.Wheel, QEvent.Type.Show}:
            self.schedule()
        return False

    def refresh(self) -> None:
        """Prepare and cluster the current filtered viewport with bounded queries."""
        self._timer.stop()
        self._invalidate_menus()
        focus_index = next(
            (i for i, button in enumerate(self._buttons) if button.hasFocus()), None
        )
        width = self.view.viewport().width()
        self.setGeometry(0, self.view.RULER_HEIGHT, width, self.HEIGHT)
        start = self.view.mapToScene(0, 0).x() / self.view.scale_factor
        end = self.view.mapToScene(width, 0).x() / self.view.scale_factor
        major, _minor, _opacity = self.view._ruler.calculate_active_levels(
            end - start, width
        )
        converter = EventItem._calendar_converter
        query = _ViewportQuery(
            self._generation,
            converter,
            start,
            end,
            self.view._ruler.NUMERIC_LEVEL_STEPS[major],
            major >= TickLevel.YEAR,
        )
        self.projections = tuple(query.project(event) for event in self.events)
        for button in self._buttons:
            button.hide()
            button.deleteLater()
        self._buttons = []
        rows = []
        for projection in self.projections:
            for occurrence in projection.occurrences:
                pixel_x = self.view.mapFromScene(
                    occurrence.start * self.view.scale_factor, 0
                ).x()
                rows.append(
                    (
                        float(pixel_x),
                        projection,
                        format_occurrence(occurrence.start, converter),
                    )
                )
            if projection.error:
                rows.append((80.0, projection, projection.error))
            if projection.next_index is not None:
                rows.append(
                    (float(max(80, width - 180)), projection, _MORE_OCCURRENCES)
                )
        clusters = self._cluster_rows(rows, width)
        for x, cluster in clusters:
            self._add_cluster(x, cluster, query)
        if focus_index is not None and self._buttons:
            self._buttons[min(focus_index, len(self._buttons) - 1)].setFocus()
        self.setGeometry(0, self.view.RULER_HEIGHT, width, self.HEIGHT)
        self.setVisible(bool(clusters))
        self.raise_()

    def _cluster_rows(
        self, rows: list[tuple[float, RecurrenceProjection, str]], width: int
    ) -> list[tuple[float, list[tuple[RecurrenceProjection, str]]]]:
        """Cluster overlapping label extents without moving their original date pins."""
        measured = [
            (
                marker_bounds(x, width, p.event.name, caption, self.font())[0],
                x,
                p,
                caption,
            )
            for x, p, caption in rows
        ]
        clusters: list[tuple[float, list[tuple[RecurrenceProjection, str]]]] = []
        right = -1.0
        for bounds, x, projection, caption in sorted(
            measured, key=lambda row: (row[0].left(), row[1], row[2].event.id)
        ):
            if clusters and bounds.left() < right + 6:
                clusters[-1][1].append((projection, caption))
                right = max(right, bounds.right())
            else:
                clusters.append((x, [(projection, caption)]))
                right = bounds.right()
        return clusters

    def _add_cluster(
        self,
        x: float,
        rows: list[tuple[RecurrenceProjection, str]],
        query: _ViewportQuery,
    ) -> None:
        projection, caption = rows[0]
        event = projection.event
        label = event.name if len(rows) == 1 else f"{len(rows)} occurrences"
        button = OccurrenceMarker(
            label,
            caption,
            self,
            presentation=projection.presentation,
            pinned=not projection.error and caption != _MORE_OCCURRENCES,
        )
        button.setProperty("sourceEventId", event.id if len(rows) == 1 else None)
        button.setChecked(len(rows) == 1 and event.id == self._selected_id)
        excerpt = re.sub(r"<[^>]*>", "", event.description).strip()[:240]
        button.setToolTip(f"{event.name}\n{caption}\n{excerpt}")
        button.setAccessibleName(f"{label}: {caption}")
        button.place_at(x, self.width())
        button.clicked.connect(lambda: self._open_cluster(button, rows, query))
        button.show()
        self._buttons.append(button)

    def _open_cluster(
        self,
        button: OccurrenceMarker,
        rows: list[tuple[RecurrenceProjection, str]],
        query: _ViewportQuery,
    ) -> None:
        if query.generation != self._generation or button not in self._buttons:
            return
        self._close_menu()
        session = _MenuSession(button, query)
        self._menu_session = session
        self._show_menu(session, rows, initial=True)

    def _show_menu(
        self,
        session: _MenuSession,
        rows: list[tuple[RecurrenceProjection, str]],
        *,
        initial: bool,
    ) -> None:
        if not self._session_is_current(session):
            return
        menu = QMenu(self)
        self._menu = menu
        menu.aboutToHide.connect(lambda m=menu: self._forget_menu(m))
        menu.aboutToHide.connect(menu.deleteLater)
        select_on_open = initial and len(rows) == 1 and rows[0][1] != _MORE_OCCURRENCES
        for projection, caption in rows:
            action = menu.addAction(f"{projection.event.name} · {caption}")
            if caption == _MORE_OCCURRENCES:
                action.triggered.connect(
                    lambda _checked=False, p=projection: self._more(menu, session, p)
                )
            elif not select_on_open:
                action.triggered.connect(
                    lambda _checked=False, identity=projection.event.id: self._select(
                        identity, session
                    )
                )
        if len(rows) == 1:
            excerpt = re.sub(r"<[^>]*>", "", rows[0][0].event.description).strip()[:240]
            if excerpt:
                description = menu.addAction(excerpt)
                description.setEnabled(False)
        marker = session.marker
        menu.popup(marker.mapToGlobal(marker.rect().bottomLeft()))
        if select_on_open:
            self._select(rows[0][0].event.id, session)

    def _more(
        self,
        menu: QMenu,
        session: _MenuSession,
        projection: RecurrenceProjection,
    ) -> None:
        if not self._session_is_current(session) or projection.next_index is None:
            return

        def continue_after_close() -> None:
            if isValid(self):
                QTimer.singleShot(
                    0, self, lambda: self._show_next_page(session, projection)
                )

        # Qt can hide the menu before emitting QAction.triggered. Let its deferred
        # deletion finish restoring focus before opening the continuation popup.
        menu.destroyed.connect(continue_after_close)
        if self._menu is menu:
            menu.close()

    def _show_next_page(
        self, session: _MenuSession, projection: RecurrenceProjection
    ) -> None:
        if not self._session_is_current(session):
            return
        page = session.query.project(projection.event, projection.next_index)
        rows = [
            (page, format_occurrence(o.start, session.query.converter))
            for o in page.occurrences
        ]
        if page.next_index is not None:
            rows.append((page, _MORE_OCCURRENCES))
        continuation = _MenuSession(session.marker, session.query)
        self._menu_session = continuation if rows else None
        if rows:
            self._show_menu(continuation, rows, initial=False)

    def _session_is_current(self, session: _MenuSession) -> bool:
        return (
            self._menu_session is session
            and session.query.generation == self._generation
            and session.marker in self._buttons
            and isValid(session.marker)
        )

    def _select(self, identity: str, session: _MenuSession) -> None:
        if self._session_is_current(session):
            self.event_selected.emit(identity)

    def _invalidate_menus(self) -> None:
        self._generation += 1
        self._menu_session = None
        self._close_menu()

    def _close_menu(self) -> None:
        if self._menu is not None:
            self._menu.close()

    def _forget_menu(self, menu: QMenu) -> None:
        if self._menu is menu:
            self._menu = None

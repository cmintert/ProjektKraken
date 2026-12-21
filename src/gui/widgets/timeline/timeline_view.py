"""Timeline View Module.

Provides the TimelineView class for rendering and interacting with the timeline.
"""

import logging
import time
from copy import deepcopy
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import (
    QPointF,
    QRect,
    QRectF,
    QSettings,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QResizeEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsView, QSizePolicy, QWidget

from src.core.authoring_scope import AuthoringScope
from src.core.command import LoreMutationEffect
from src.core.event_timing.presentation import (
    TemporalPresentation,
    event_navigation_context,
    present_exact_legacy_event,
)
from src.core.events import Event
from src.core.temporal_context import TemporalResolutionContext
from src.core.temporal_expression import ResolvedTemporalBounds
from src.core.theme_manager import ThemeManager
from src.core.timeline_visibility import DependencyVisibility
from src.gui.utils.theme_connections import connect_theme
from src.gui.widgets.empty_state_widget import EmptyStateWidget
from src.gui.widgets.timeline.dependency_layer import TimelineDependencyLayer
from src.gui.widgets.timeline.event_item import EventItem
from src.gui.widgets.timeline.group_band_item import GroupBandItem
from src.gui.widgets.timeline.group_band_manager import GroupBandManager
from src.gui.widgets.timeline.group_label_overlay import GroupLabelOverlay
from src.gui.widgets.timeline.layout_history import TimelineLayoutHistory
from src.gui.widgets.timeline.movement import TimelineMovementPresenter
from src.gui.widgets.timeline.recurrence_strip import RecurrenceStrip
from src.gui.widgets.timeline.time_indicators import TimelineTimeIndicators
from src.gui.widgets.timeline.timeline_scene import (
    CurrentTimeLineItem,
    PlayheadItem,
    TimelineScene,
)
from src.gui.widgets.timeline_ruler import TickLevel, TimelineRuler
from src.services.timeline_event_preparation_service import (
    PreparedTimelineEvents,
    TimelineEventPreparationService,
)

if TYPE_CHECKING:
    from src.gui.workers.layout_worker import LayoutWorker

# Import TimelineLanePacker inside __init__ to avoid circular import
# from src.gui.widgets.timeline_lane_packer import TimelineLanePacker

logger = logging.getLogger(__name__)

_TICK_VISIBILITY_BUFFER_PX = 50


class TimelineView(QGraphicsView):
    """Custom Graphics View for displaying the TimelineScene.

    Handles:
    - Rendering the infinite ruler and grid (Foreground).
    - Zoom/Pan interaction.
    - Coordinate mapping between dates and pixels.
    - Playhead/scrubber for timeline playback.
    """

    event_selected = Signal(str)
    playhead_time_changed = Signal(float)  # Emitted when playhead position changes
    current_time_changed = Signal(float)  # Emitted when current time is changed
    event_date_changed = Signal(str, float)  # (event_id, new_lore_date)
    create_event_requested = Signal()  # Emitted from empty state action
    layout_requested = Signal()
    navigation_context_changed = Signal(dict)

    # Use the tallest event type height for lane spacing
    LANE_HEIGHT = EventItem.DURATION_EVENT_HEIGHT
    CALENDAR_RULER_HEIGHT = 50
    RULER_HEIGHT = 82  # Separate time identity labels from calendar tick text.

    # Zoom limits
    MIN_ZOOM = 0.000001  # Maximum zoom out (0.0001% of normal)
    MAX_ZOOM = 100.0  # Maximum zoom in (100x normal)

    # Horizontal navigation is intentionally local to the active zoom. The
    # window is rebased as users approach an edge, preserving unlimited travel
    # without mapping millennia onto a minimum-size scrollbar thumb.
    HORIZONTAL_WINDOW_VIEWPORTS = 20.0
    HORIZONTAL_REBASE_MARGIN = 0.1

    # Ruler & Playhead Constants
    # Time identities are resolved through theme roles at paint time.
    PLAYHEAD_HANDLE_WIDTH = 20
    PLAYHEAD_HANDLE_RECT_HEIGHT = 12
    PLAYHEAD_HANDLE_TRI_HEIGHT = 8
    PLAYHEAD_EVENT_SNAP_DISTANCE_PX = 12.0

    MAJOR_TICK_HEIGHT = 12
    MINOR_TICK_HEIGHT = 8

    # Special "All Events" group
    ALL_EVENTS_GROUP_NAME = "All events"

    def __init__(self, parent: QWidget | None = None) -> None:
        """Initializes the TimelineView.

        Args:
            parent (QWidget, optional): The parent widget. Defaults to None.

        """
        super().__init__(parent)

        # Expanding policy lets the view fill available dock space and
        # prevents collapse when the parent dock is resized.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._graphics_scene = TimelineScene(self)
        self.setScene(self._graphics_scene)

        axis_pen = QPen(QColor(ThemeManager().get_theme()["timeline_grid"]))
        axis_pen.setCosmetic(True)
        self._axis_line = self.graphics_scene.addLine(-1e12, 0, 1e12, 0, axis_pen)
        self._drop_lines: dict[str, QGraphicsLineItem] = {}

        # Import here to avoid circular import
        from src.gui.widgets.timeline_lane_packer import TimelineLanePacker

        # Initialize semantic ruler engine
        self._ruler = TimelineRuler()

        # Initialize lane packer for event organization
        self._lane_packer = TimelineLanePacker()

        # Connect to theme manager to trigger redraw of foreground (ruler)
        # Use shiboken6 to check if the C++ object is still valid
        from shiboken6 import isValid

        connect_theme(
            self, lambda t: self.viewport().update() if isValid(self) else None
        )
        connect_theme(
            self, lambda t: self._update_corner_widget(t) if isValid(self) else None
        )

        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._horizontal_window_initialized = False
        self._horizontal_rebase_in_progress = False
        self.horizontalScrollBar().sliderReleased.connect(
            self._on_horizontal_slider_released
        )

        # Force full viewport updates to prevent ruler distortion during panning
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)

        # Viewport alignment
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.events: list[Event] = []
        self._standalone_anchors: dict[str, ResolvedTemporalBounds] | None = None
        self._event_items: dict[str, EventItem] = {}
        self._dependencies = TimelineDependencyLayer()
        self._authoring_scope = AuthoringScope()
        self._history_reveal: frozenset[str] = frozenset()
        self._scope_source_events: list[Event] = []
        self._dependency_route_timer = QTimer(self)
        self._dependency_route_timer.setSingleShot(True)
        self._dependency_route_timer.timeout.connect(self._prepare_dependency_routes)
        self.graphics_scene.changed.connect(self._schedule_dependency_routes)
        self.scale_factor = 20.0
        self._initial_fit_pending = False
        self._has_done_initial_fit = False  # Only fit_all on first load

        # Track current zoom level
        self._current_zoom = 1.0
        self._snap_playhead_to_events = False

        # Playhead/scrubber setup
        self._playhead = PlayheadItem()
        self.graphics_scene.addItem(self._playhead)
        self._playhead.set_time(0.0, self.scale_factor)

        # Connect playhead drag
        self._playhead.on_moved = self._on_playhead_moved

        # Current time line setup (distinct from playhead)
        self._current_time_line = CurrentTimeLineItem()
        self.graphics_scene.addItem(self._current_time_line)
        self._current_time_line.set_time(0.0, self.scale_factor)
        # Hide initially - only show when explicitly set by user
        self._current_time_line.hide()

        # Playback state
        self._playback_timer = QTimer()
        self._playback_timer.timeout.connect(self._advance_playhead)
        self._playback_step = 1.0  # Default step: 1 day per tick
        self._playback_interval = 100  # Default: 100ms between ticks

        # Restore persisted playhead time
        settings = QSettings()
        # Default to 0.0 only if not set
        persisted_time = cast(
            float, settings.value("timeline/playhead_time", 0.0, type=float)
        )

        # Async layout worker infrastructure
        self._thread_pool = QThreadPool.globalInstance()
        self._layout_in_progress = False
        self._layout_worker: LayoutWorker | None = None
        self._pending_layout_request: float | None = None
        self._layout_start_time: float = 0.0
        self._layout_generation = 0
        self._lane_history = TimelineLayoutHistory()
        self._active_layout_generation = 0
        self._layout_request_token = 0
        self._active_layout_token: int | None = None
        self._incremental_layout_timer = QTimer(self)
        self._incremental_layout_timer.setSingleShot(True)
        self._incremental_layout_timer.setInterval(50)
        self._incremental_layout_timer.timeout.connect(self.repack_events)

        # Threshold for using async layout (number of events)
        self.ASYNC_LAYOUT_THRESHOLD = 50

        # Group band manager (will be initialized when data provider is set)
        self._band_manager: GroupBandManager | None = None
        self._data_provider = None

        # Group label overlay for fixed lane labels
        self._label_overlay = GroupLabelOverlay(self)
        self._label_overlay.setGeometry(
            0, self.RULER_HEIGHT, GroupLabelOverlay.LABEL_WIDTH, 0
        )
        self._label_overlay.raise_()  # Ensure overlay is on top

        # Track duplicate event items created for "All events" group
        self._duplicate_event_items: list[EventItem] = []
        self.movement = TimelineMovementPresenter(self)

        # Initialize grouping state (will be set by set_grouping_config)
        self._grouping_tag_order: list[str] = []
        self._grouping_mode = "DUPLICATE"

        # Set corner widget for themed scrollbar corner
        self._update_corner_widget(ThemeManager().get_theme())

        # Empty state overlay (parented to viewport, not the scene)
        self._empty_state = EmptyStateWidget(
            title="Timeline Empty",
            description="Your world's history begins here.",
            parent=self.viewport(),
        )
        self._empty_state.add_action(
            "Create Event", self.create_event_requested.emit, primary=True
        )
        self._empty_state.show()
        self.time_indicators = TimelineTimeIndicators(self)
        self._recurring_events: list[Event] = []
        self.recurrence_strip = RecurrenceStrip(self)
        self.recurrence_strip.event_selected.connect(self.event_selected.emit)
        self._programmatic_time_change = False

        # Restore only after all consumers of playhead changes are initialized.
        if persisted_time != 0.0:
            self.set_playhead_time(persisted_time)

    @property
    def graphics_scene(self) -> TimelineScene:
        """Return the scene without shadowing ``QGraphicsView.scene``."""
        return self._graphics_scene

    def minimumSizeHint(self) -> QSize:
        """Override minimum size hint to allow vertical shrinking.

        By default, QGraphicsView uses the scene rect to determine
        its minimum size, which prevents the dock from being resized
        smaller than the content. We override this to allow free resizing.

        Returns:
            QSize: Reserve room for empty guidance while it is visible.

        """
        if hasattr(self, "_empty_state") and not self._empty_state.isHidden():
            viewport = self.viewport()
            content = self._empty_state.heightForWidth(viewport.width())
            chrome = self.height() - viewport.height()
            return QSize(200, self.RULER_HEIGHT + content + chrome)
        return QSize(200, 100)

    def sizeHint(self) -> QSize:
        """Return a stable preferred size.

        Returns:
            QSize: Comfortable default size for the timeline view.
        """
        return QSize(600, 200)

    def _on_playhead_moved(self, x_pos: float) -> None:
        """Called when playhead is dragged manually.

        Updates the internal time and emits signal.
        """
        if self._programmatic_time_change:
            return
        new_time = self._manual_playhead_time(x_pos)
        self._playhead._time = new_time  # Directly update internal state
        self.playhead_time_changed.emit(new_time)
        self.update_events_temporal_state()

    def set_playhead_event_snapping(self, enabled: bool) -> None:
        """Enable or disable manual playhead snapping to nearby event dates."""
        self._snap_playhead_to_events = enabled

    def is_playhead_event_snapping_enabled(self) -> bool:
        """Return whether manual playhead movement snaps to event dates."""
        return self._snap_playhead_to_events

    def _manual_playhead_time(self, scene_x: float) -> float:
        """Resolve one manual playhead position, applying screen-space snapping."""
        candidate = scene_x / self.scale_factor
        if not self._snap_playhead_to_events or not self.events:
            self.time_indicators.queue({}, round(candidate, 4))
            return round(candidate, 4)

        nearest = min(
            self.events, key=lambda event: abs(event.require_date() - candidate)
        )
        distance_px = (
            abs(nearest.require_date() - candidate)
            * self.scale_factor
            * self._current_zoom
        )
        if distance_px <= self.PLAYHEAD_EVENT_SNAP_DISTANCE_PX:
            self.time_indicators.queue(
                event_navigation_context(nearest, EventItem._calendar_converter),
                nearest.require_date(),
            )
            return nearest.require_date()
        self.time_indicators.queue({}, round(candidate, 4))
        return round(candidate, 4)

    def _on_event_drag_complete(self, event_id: str, new_lore_date: float) -> None:
        """Finish the gesture using the presenter's last requested pointer date."""
        self.movement.finish(event_id, new_lore_date)

    def _update_corner_widget(self, theme: dict) -> None:
        """Updates the corner widget background to match the theme.

        Args:
            theme: The theme dictionary.

        """
        scrollbar_bg = theme.get("scrollbar_bg", theme.get("app_bg", "#2B2B2B"))
        corner = QWidget()
        corner.setStyleSheet(f"background-color: {scrollbar_bg};")
        self.setCornerWidget(corner)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Handles resize events to ensure initial fit works correctly."""
        center_date = None
        if self._horizontal_window_initialized:
            # Qt has already applied the new widget size when resizeEvent runs.
            # Recover the former viewport center from the reported width delta
            # so responsive resizing does not shift the visible lore date.
            width_delta = event.oldSize().width() - event.size().width()
            old_viewport_width = self.viewport().width() + width_delta
            old_center_x = max(0, old_viewport_width // 2)
            center_date = (
                self.mapToScene(old_center_x, self.viewport().rect().center().y()).x()
                / self.scale_factor
            )
        super().resizeEvent(event)
        fitted = False
        if self._initial_fit_pending and self.width() > 0 and self.height() > 0:
            self._lane_history.clear()
            self.fit_all()
            self._initial_fit_pending = False
            self._has_done_initial_fit = True
            fitted = True

        if center_date is not None and not fitted:
            self._set_horizontal_window(center_date)

        # Ensure playhead zoom is updated if view size affects it
        if self._playhead and hasattr(self, "_current_zoom"):
            self._playhead.set_zoom(self._current_zoom * self.scale_factor)

        # Update label overlay geometry to match viewport
        if hasattr(self, "_label_overlay"):
            viewport_height = self.viewport().height()
            self._label_overlay.setGeometry(
                0,
                self.RULER_HEIGHT,
                GroupLabelOverlay.LABEL_WIDTH,
                viewport_height - self.RULER_HEIGHT,
            )

            # Update label positions
            self._update_label_overlay()

        # Reserve the sticky ruler for dates and playhead scrubbing.
        if hasattr(self, "_empty_state"):
            vp = self.viewport()
            self._empty_state.setGeometry(
                0,
                self.RULER_HEIGHT,
                vp.width(),
                max(0, vp.height() - self.RULER_HEIGHT),
            )
            if not self._empty_state.isHidden():
                self.updateGeometry()

    # Height allocated for sticky parent context tier
    CONTEXT_TIER_HEIGHT = 14

    def set_dependency_visibility(self, mode: DependencyVisibility) -> None:
        """Filter painting without invalidating routes or changing authoring state."""
        self._dependencies.visibility = mode
        if mode != DependencyVisibility.OFF:
            self._schedule_dependency_routes()
        else:
            self._dependency_route_timer.stop()
        self.viewport().update()

    def dependency_visibility(self) -> DependencyVisibility:
        """Return the current presentation choice."""
        return self._dependencies.visibility

    def set_dependency_selection(self, event_id: str | None) -> None:
        """Receive accepted selection without navigating or selecting scene items."""
        self._dependencies.selected_event_id = event_id
        self.recurrence_strip.set_selected_event(event_id)
        self._schedule_dependency_routes()
        self.viewport().update()

    def drawBackground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        """Draw noninteractive timing strands beneath event content."""
        super().drawBackground(painter, rect)
        viewport = QRectF(self.viewport().rect())
        viewport.setTop(self.RULER_HEIGHT)
        self._dependencies.paint(
            painter,
            [*self._event_items.values(), *self._duplicate_event_items],
            [
                item
                for item in self.graphics_scene.items()
                if isinstance(item, GroupBandItem)
            ],
            viewport,
            ThemeManager().get_theme(),
            prepared_only=True,
        )
        if self._dependencies.routing_pending:
            self._schedule_dependency_routes()

    @Slot()
    def _schedule_dependency_routes(self) -> None:
        """Coalesce geometry changes; drawing never starts a cold routing batch."""
        if self._dependencies.preview_active:
            return
        if (
            self._dependencies.visible_dependencies()
            and not self._dependency_route_timer.isActive()
        ):
            self._dependency_route_timer.start(0)

    @Slot()
    def _prepare_dependency_routes(self) -> None:
        """Measure and cache the settled generation outside the paint callback."""
        if self._dependencies.preview_active:
            return
        if not self._dependencies.visible_dependencies() or self._layout_in_progress:
            return
        image = QImage(1, 1, QImage.Format.Format_ARGB32)
        painter = QPainter(image)
        try:
            painter.setWorldTransform(self.viewportTransform())
            self._dependencies.curves(
                [*self._event_items.values(), *self._duplicate_event_items],
                painter,
                self.RULER_HEIGHT,
            )
        finally:
            painter.end()
        self.viewport().update()

    def drawForeground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        """Draws a semantic zoom ruler at the top of the viewport.

        Features:
        - Semantic Level of Detail (LOD) with smooth transitions
        - Opacity interpolation for emerging minor ticks
        - Label collision avoidance
        - Sticky parent context label
        """

        # 1. Switch to Screen Coordinates
        painter.save()
        painter.resetTransform()

        viewport_rect = self.viewport().rect()
        w = viewport_rect.width()
        h = self.RULER_HEIGHT
        calendar_h = self.CALENDAR_RULER_HEIGHT
        context_h = self.CONTEXT_TIER_HEIGHT

        # Get theme with error handling for test environments
        try:
            theme = ThemeManager().get_theme()
        except (KeyError, AttributeError) as e:
            logger.warning(f"Theme not available, using defaults: {e}")
            palette = self.palette()
            theme = {
                "surface": palette.window().color().name(),
                "border": palette.mid().color().name(),
            }

        # 2. Draw context tier background (top band)
        painter.setBrush(QColor(theme["surface"]))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(0, 0, w, context_h)

        # 3. Draw main ruler background
        painter.setBrush(QColor(theme["surface"]))
        painter.drawRect(0, context_h, w, h - context_h)

        # Bottom line separating ruler from content
        painter.setPen(QPen(QColor(theme["border"]), 1))
        painter.drawLine(0, h, w, h)

        # 4. Determine visible time range
        left_scene_x = self.mapToScene(0, 0).x()
        right_scene_x = self.mapToScene(w, 0).x()

        start_date = left_scene_x / self.scale_factor
        end_date = right_scene_x / self.scale_factor
        date_range = end_date - start_date

        if date_range <= 0:
            painter.restore()
            return

        # 5. Calculate ticks using semantic ruler engine
        ticks = self._ruler.calculate_ticks(
            start_date=start_date,
            end_date=end_date,
            viewport_width=w,
            scale_factor=self.scale_factor,
        )

        # 6. Apply collision avoidance
        ticks = self._ruler.avoid_collisions(ticks, label_width=45)

        # 7. Setup fonts
        major_font, minor_font = self._setup_ruler_fonts(painter)

        # 8. Draw ticks with opacity
        for tick in ticks:
            # Calculate screen position using mapFromScene for accuracy
            scene_x = tick.position * self.scale_factor
            screen_pos = self.mapFromScene(QPointF(scene_x, 0))
            screen_x = screen_pos.x()

            # Skip if outside viewport (with buffer)
            if (
                screen_x < -_TICK_VISIBILITY_BUFFER_PX
                or screen_x > w + _TICK_VISIBILITY_BUFFER_PX
            ):
                continue

            # Determine tick styling
            if tick.is_major:
                tick_height = self.MAJOR_TICK_HEIGHT
                painter.setFont(major_font)
                text_color = QColor(theme["text_main"])
            else:
                tick_height = self.MINOR_TICK_HEIGHT
                painter.setFont(minor_font)
                text_color = QColor(theme["supporting_caption"])

            # Apply opacity for fade-in effect
            tick_color = QColor(theme["supporting_caption"])

            # Draw tick line
            painter.setPen(QPen(tick_color, 1))
            painter.drawLine(
                int(screen_x), calendar_h - tick_height, int(screen_x), calendar_h
            )

            # Draw label if present
            if tick.label:
                painter.setPen(text_color)
                # Position labels in the main ruler area (below context tier)
                label_rect = QRectF(
                    screen_x + 4, context_h + 2, 70, calendar_h - context_h - 14
                )
                painter.drawText(
                    label_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    tick.label,
                )

            # Draw vertical grid line (subtle)
            if tick.is_major:
                grid_color = QColor(theme["timeline_grid"])
                painter.setPen(QPen(grid_color, 1))
                painter.drawLine(
                    int(screen_x), h, int(screen_x), viewport_rect.height()
                )

        # 9. Draw sticky parent context label
        major_level = next(
            (tick.level for tick in ticks if tick.is_major),
            TickLevel.YEAR,
        )
        if context_label := self._ruler.get_parent_context(start_date, major_level):
            painter.setFont(minor_font)
            painter.setPen(QColor(theme["primary"]))
            painter.drawText(
                QRectF(8, 2, w - 16, context_h - 4),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                context_label,
            )

        # 8. Draw Playhead Handle (on top of everything else)
        self.time_indicators.paint(painter)
        self._draw_playhead_handle(painter, QRectF(rect))

        # 9. Clean up
        painter.restore()

    def _draw_playhead_handle(self, painter: QPainter, rect: QRectF) -> None:
        """Draws a handle for the playhead in the ruler area."""
        if not self._playhead.isVisible():
            return
        playhead_time = self._playhead.get_time(self.scale_factor)

        # Convert to screen coordinates
        playhead_scene_x = playhead_time * self.scale_factor
        playhead_screen_pos = self.mapFromScene(playhead_scene_x, 0)
        screen_x = playhead_screen_pos.x()

        # The handle is painted in viewport pixels, not scene coordinates.
        if screen_x < 0 or screen_x > self.viewport().width():
            return

        # Draw Handle
        # A pentagon shape pointing down
        # Width: 14px, Height: 12px

        theme = ThemeManager().get_theme()
        handle_color = QColor(theme["timeline_viewed_time"])
        if getattr(self, "_dragging_playhead", False):
            handle_color = QColor(theme["action_secondary_pressed_border"])
        elif getattr(self, "_playhead_hovered", False):
            handle_color = QColor(theme["action_secondary_hover_border"])

        painter.setBrush(handle_color)
        painter.setPen(Qt.PenStyle.NoPen)

        # Define shape: Pentagon
        # Top-Left, Top-Right, Bottom-Tip
        # Actually let's do a simple pentagon: rectangle top + triangle bottom
        w = self.PLAYHEAD_HANDLE_WIDTH
        h_rect = self.PLAYHEAD_HANDLE_RECT_HEIGHT
        h_tri = self.PLAYHEAD_HANDLE_TRI_HEIGHT

        x = screen_x

        path = QPainterPath()
        # Start top-left of the rect part
        path.moveTo(x - w / 2, 0)
        # Top-right
        path.lineTo(x + w / 2, 0)
        # Bottom-right of rect
        path.lineTo(x + w / 2, h_rect)
        # Tip
        path.lineTo(x, h_rect + h_tri)
        # Bottom-left of rect
        path.lineTo(x - w / 2, h_rect)
        # Close
        path.closeSubpath()

        painter.drawPath(path)

    def set_ruler_calendar(self, converter: Any) -> None:
        """Configures the ruler with calendar-aware date divisions.

        Configures the ruler with calendar-aware date divisions.

        Args:
            converter (CalendarConverter): Converter instance or None.

        """
        self.movement.cancel()
        self._standalone_anchors = None
        self._ruler.set_calendar_converter(converter)
        self.recurrence_strip.schedule()
        self._dependencies.set_display_calendar(self.events, converter)
        self._layout_generation += 1
        self.viewport().update()

    def set_events(
        self, events: list[Event], *, preserve_playhead: bool = False
    ) -> None:
        """Reconcile event items on the GUI thread, then request their layout."""
        self._scope_source_events = list(events)
        self.movement.cancel()
        context = getattr(self, "_temporal_context", None)
        self._dependencies.set_world_events(
            context.events() if context is not None else events
        )
        events = self.scoped_events(events)
        self._incremental_layout_timer.stop()
        self._clear_duplicates()
        self._standalone_anchors = None
        existing = {
            item.event.id: item
            for item in self.graphics_scene.items()
            if isinstance(item, EventItem)
        }
        display_context = context
        presentations = (
            self._standalone_presentations(events) if context is None else None
        )
        if presentations is not None:
            self._standalone_anchors = {
                f"event:{event_id}": ResolvedTemporalBounds(
                    timing.start.possible_start,
                    timing.start.possible_end,
                    upper_inclusive=True,
                )
                for event_id, timing in presentations.items()
            }
            events = [
                replace(
                    event,
                    lore_duration=event.lore_duration or 0.0,
                    attributes=deepcopy(event.attributes),
                )
                for event in events
            ]
        elif display_context is None and all(
            "_temporal_v2" not in event.attributes for event in events
        ):
            # Detached legacy Events have no timing dependencies. Resolve the
            # batch before item creation instead of solving once per label.
            display_context = TemporalResolutionContext.build(
                events, EventItem._calendar_converter
            )
        prepared = TimelineEventPreparationService.replace(
            events,
            set(existing) | set(self._drop_lines),
            display_context,
        )
        if context is None and display_context is not None:
            self._standalone_anchors = display_context.resolution.anchors()
        self._event_items = existing
        self._reconcile_event_items(prepared, presentations)
        self._layout_generation += 1
        self._empty_state.setVisible(not self.events and not self._recurring_events)
        self.updateGeometry()
        if not self.events and not self._recurring_events:
            self._empty_state.raise_()
        self.repack_events()
        self._finish_event_replacement(
            preserve_playhead=preserve_playhead or bool(self._authoring_scope.tags)
        )

    @staticmethod
    def _standalone_presentations(
        events: list[Event],
    ) -> dict[str, TemporalPresentation] | None:
        """Prepare exact timing only when the entire detached batch is eligible."""
        presentations: dict[str, TemporalPresentation] = {}
        for event in events:
            if event.id in presentations:
                return None
            timing = present_exact_legacy_event(event, EventItem._calendar_converter)
            if timing is None:
                return None
            presentations[event.id] = timing
        return presentations

    def _reconcile_event_items(
        self,
        prepared: PreparedTimelineEvents,
        presentations: dict[str, TemporalPresentation] | None = None,
    ) -> None:
        """Apply a data-only plan without transferring scene ownership."""
        presentations = presentations or {}
        self.events = list(prepared.events)
        self._unplaced_events = list(prepared.unplaced)
        self._recurring_events = list(prepared.recurring)
        self.recurrence_strip.set_events(prepared.recurring)
        if prepared.unplaced:
            self._empty_state.set_message("No resolved Event starts")
            self._empty_state.set_description(
                "Events with unresolved starts remain in the Explorer. Open their timing controls to repair their references."
            )
        else:
            self._empty_state.set_message("Timeline Empty")
            self._empty_state.set_description("Your world's history begins here.")
        for event_id in prepared.removed_ids:
            item = self._event_items.pop(event_id, None)
            if item is not None:
                self.graphics_scene.removeItem(item)
            line = self._drop_lines.pop(event_id, None)
            if line is not None:
                self.graphics_scene.removeItem(line)
        for event in prepared.upserts:
            item = self._event_items.get(event.id)
            presentation = presentations.get(event.id)
            if item is None:
                item = EventItem(event, self.scale_factor, presentation=presentation)
                item.on_drag_complete = self._on_event_drag_complete
                item.on_drag_start = self.movement.begin
                item.on_drag_preview = self.movement.preview
                self.graphics_scene.addItem(item)
                self._event_items[event.id] = item
            else:
                item.update_event(event, presentation=presentation)
            if event.id not in self._drop_lines:
                self._drop_lines[event.id] = self._create_drop_line(
                    item.x(), -self.RULER_HEIGHT, 80
                )
            self._drop_lines[event.id].setLine(
                item.x(), -self.RULER_HEIGHT, item.x(), item.y()
            )
        self._dependencies.set_display_items(self._event_items.values())
        # Grouped copies also receive non-geometric refreshes without a repack.
        updates = {event.id: event for event in prepared.upserts}
        for duplicate in self._duplicate_event_items:
            if duplicate.event.id in updates:
                duplicate.update_event(
                    updates[duplicate.event.id],
                    presentation=presentations.get(duplicate.event.id),
                )

    def _finish_event_replacement(self, *, preserve_playhead: bool = False) -> None:
        """Retain scene extent, initial fitting and initial playhead behavior."""
        sources = self._placed_event_sources()
        if not sources:
            self._update_scene_rect_default()
            self._has_done_initial_fit = True
            return
        for event_id, line in self._drop_lines.items():
            item = self._event_items[event_id]
            line.setLine(item.x(), -self.RULER_HEIGHT, item.x(), item.y())
        self._update_scene_rect_from_events(sources)
        if self._playhead._time == 0 and not preserve_playhead:
            self.set_playhead_time(
                (sources[0].require_date() + sources[-1].require_date()) / 2
            )
        if not self._has_done_initial_fit:
            if self.isVisible() and self.width() > 0 and self.height() > 0:
                self._lane_history.clear()
                self.fit_all()
                self._initial_fit_pending = False
                self._has_done_initial_fit = True
            else:
                self._initial_fit_pending = True

    def apply_event_effects(self, effects: list[LoreMutationEffect]) -> None:
        """Patch surviving items and coalesce geometric changes into one repack."""
        updated = {event.id: event for event in self._scope_source_events}
        for effect in effects:
            event_id = effect["object_id"]
            if effect["operation"] == "delete":
                updated.pop(event_id, None)
            elif (snapshot := effect["snapshot"]) is not None:
                updated[event_id] = Event.from_dict(snapshot)
        self._scope_source_events = list(updated.values())
        if self._authoring_scope.tags:
            self.set_events(self._scope_source_events)
            return
        self.movement.cancel()
        self._standalone_anchors = None
        self._dependencies.apply_effects(effects)
        prepared = TimelineEventPreparationService.apply_effects(
            [
                *self.events,
                *self._recurring_events,
                *getattr(self, "_unplaced_events", []),
            ],
            effects,
        )
        if prepared.layout_changed:
            self._clear_duplicates()
            self._layout_generation += 1
        self._reconcile_event_items(prepared)
        self._empty_state.setVisible(not self.events and not self._recurring_events)
        self.updateGeometry()
        if not self.events:
            self._incremental_layout_timer.stop()
            self._lane_history.clear()
            self._update_scene_rect_default()
        else:
            self._update_scene_rect_from_events(self._placed_event_sources())
            if prepared.layout_changed:
                self._incremental_layout_timer.start()

    def _create_drop_line(
        self, x: float, top: float, bottom: float
    ) -> QGraphicsLineItem:
        """Create a dashed event guide that remains one pixel wide on screen."""
        pen = QPen(QColor(80, 80, 80), 1, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        line = self.graphics_scene.addLine(x, top, x, bottom, pen)
        line.setZValue(-1)
        return line

    @staticmethod
    def _event_layout_signature(event: Event | None) -> tuple[object, ...] | None:
        """Return fields that can change an event's timeline geometry."""
        return TimelineEventPreparationService.layout_signature(event)

    def repack_events(self) -> None:
        """Repacks events into lanes based on the current effective zoom level.

        This recalculates lane assignments to prevent overlaps as the timeline zooms in
        and out (changing the effective visual duration of text labels). Uses variable
        lane heights based on event content.

        For large datasets (>= ASYNC_LAYOUT_THRESHOLD events), uses async worker.
        For small datasets, uses synchronous packing for immediate response.
        """
        self._incremental_layout_timer.stop()
        self._layout_generation += 1
        self.layout_requested.emit()
        self.recurrence_strip.schedule()
        scopes = {"standard", "all"} | {
            "tag:" + tag for tag in self._grouping_tag_order
        }
        self._lane_history.prepare({event.id for event in self.events}, scopes)
        grouping_active = self._grouping_tag_order
        if grouping_active and self._band_manager:
            self._band_manager.refresh_occurrences(EventItem._calendar_converter)
        if not self.events:
            return

        event_count = len(self.events)

        # Cleanup duplicates before scanning scene for layout
        self._clear_duplicates()

        # Calculate effective scale (Scene scale * View zoom)
        effective_scale = self.scale_factor * self._current_zoom

        # Dispatch to swimlane layout if grouping is active
        if grouping_active and self._band_manager:
            # Validate that bands actually exist - if not, clear stale state
            bands_exist = any(
                self._band_manager.get_band(tag) for tag in grouping_active
            )
            if bands_exist:
                self._repack_grouped_events()
                self._lane_history.commit()
                return
            else:
                logger.warning(
                    "Stale grouping state detected - bands don't exist. "
                    "Falling back to standard layout."
                )
                self._grouping_tag_order = []

        # Decide between sync and async packing based on event count
        if event_count >= self.ASYNC_LAYOUT_THRESHOLD:
            self._repack_events_async(effective_scale)
        else:
            self._repack_events_sync(effective_scale)

    def _repack_events_sync(self, effective_scale: float) -> None:
        """Synchronous version of event repacking for small datasets.

        Args:
            effective_scale: The effective scale factor (scene scale * view zoom).
        """

        # Update packer with effective scale
        self._lane_packer.update_scale_factor(effective_scale)

        # Perform packing
        event_lane_assignments, lane_heights = self._lane_packer.pack_events(
            self.events, self._lane_history.snapshot(), items=self._event_items
        )

        # Apply layout
        self._apply_layout_results(event_lane_assignments, lane_heights)
        self._accept_standard_layout(event_lane_assignments, lane_heights)

    def _repack_events_async(self, effective_scale: float) -> None:
        """Asynchronous version of event repacking for large datasets.

        Args:
            effective_scale: The effective scale factor (scene scale * view zoom).
        """
        # If a layout is already in progress, mark that we need another one
        if self._layout_in_progress:
            self._pending_layout_request = effective_scale
            logger.debug("Layout already in progress, queuing new request")
            return

        from src.gui.workers.layout_worker import LayoutWorker

        self._lane_packer.update_scale_factor(effective_scale)
        intervals = self._lane_packer.measure_events(self.events, self._event_items)
        self._layout_request_token += 1
        self._active_layout_token = self._layout_request_token
        worker = LayoutWorker(
            intervals=intervals,
            request_token=self._active_layout_token,
            previous=self._lane_history.snapshot(),
        )
        worker.signals.finished.connect(
            self._on_layout_finished, Qt.ConnectionType.QueuedConnection
        )
        worker.signals.error.connect(
            self._on_layout_error, Qt.ConnectionType.QueuedConnection
        )

        # Store reference to prevent garbage collection
        self._layout_worker = worker
        self._layout_in_progress = True
        self._layout_start_time = time.perf_counter()
        self._active_layout_generation = self._layout_generation

        # Start worker in thread pool
        self._thread_pool.start(worker)

        logger.debug(f"Started async layout for {len(self.events)} events")

    @Slot(int, dict, list, float)
    def _on_layout_finished(
        self,
        request_token: int,
        lane_assignments: dict,
        lane_heights: list,
        worker_elapsed: float,
    ) -> None:
        """Apply only the current request, then dispatch any newer context."""
        if request_token != self._active_layout_token:
            return
        total_elapsed = time.perf_counter() - self._layout_start_time
        stale = self._active_layout_generation != self._layout_generation
        if not stale:
            self._apply_layout_results(lane_assignments, lane_heights)
            self._accept_standard_layout(lane_assignments, lane_heights)
        pending = self._pending_layout_request is not None
        self._release_layout_worker()
        logger.info(
            "Async layout complete: %d events, worker: %.3fs, total: %.3fs",
            len(self.events),
            worker_elapsed,
            total_elapsed,
        )
        if stale or pending:
            self.repack_events()

    def _release_layout_worker(self) -> None:
        """Release only after a callback has matched the active request token."""
        self._layout_in_progress = False
        self._layout_worker = None
        self._active_layout_token = None
        self._pending_layout_request = None

    @Slot(int, str)
    def _on_layout_error(self, request_token: int, error_message: str) -> None:
        """Ignore obsolete errors; fall back using fresh current measurements."""
        if request_token != self._active_layout_token:
            return
        stale = self._active_layout_generation != self._layout_generation
        self._release_layout_worker()
        if stale:
            self.repack_events()
            return
        logger.error("Async layout error: %s", error_message)
        self._repack_events_sync(self.scale_factor * self._current_zoom)

    def _apply_layout_results(
        self, event_lane_assignments: dict, lane_heights: list
    ) -> None:
        """Applies layout results to the scene with batch updates.

        Args:
            event_lane_assignments: Dict mapping event ID to lane index.
            lane_heights: List of lane heights.
        """
        # Calculate cumulative Y offsets for each lane
        from itertools import accumulate

        # Each offset is previous offset + previous height + padding
        first_y = self.RULER_HEIGHT + 40 + self._recurrence_content_inset()
        lane_y_offsets = list(
            accumulate((h + 10 for h in lane_heights[:-1]), initial=first_y)
        )

        # Disable view updates during batch operation for better performance
        self.setUpdatesEnabled(False)

        try:
            # Collect existing items
            existing_items = {}
            drop_lines = self._drop_lines
            for item in self.graphics_scene.items():
                if isinstance(item, EventItem):
                    existing_items[item.event.id] = item

            max_y = first_y
            for event in self.events:
                if event.id in existing_items:
                    lane_index = event_lane_assignments[event.id]
                    y = (
                        lane_y_offsets[lane_index]
                        if lane_index < len(lane_y_offsets)
                        else first_y
                    )
                    item = existing_items[event.id]
                    item.setData(0, "standard")

                    # Update zoom level for duration bar scaling
                    item.set_zoom(self._current_zoom)

                    # Set Y position and ensure visible
                    item.setY(y)
                    item.setVisible(True)
                    item._initial_y = y  # Update constraint

                    # Track max Y for scene rect
                    event_height = EventItem.get_event_height(
                        event, presentation=item.timing_presentation
                    )
                    max_y = max(max_y, y + event_height)

                    # Update drop line
                    if event.id in drop_lines:
                        line = drop_lines[event.id]
                        line.setLine(item.x(), -self.RULER_HEIGHT, item.x(), y)
                        line.setVisible(True)

            # Recalculate Scene Rect Height
            current_rect = self.graphics_scene.sceneRect()
            max_y = max_y + 40  # Add margin

            if max_y != current_rect.height():
                self.graphics_scene.setSceneRect(
                    current_rect.x(), current_rect.y(), current_rect.width(), max_y
                )

            # Update temporal state after repacking
            self.update_events_temporal_state()

        finally:
            # Re-enable view updates - this triggers a single batch update
            self.setUpdatesEnabled(True)

    def _partition_events(
        self, events: list[Any], tag_order: list[str], mode: str
    ) -> tuple[dict[str, list[Any]], list[Any]]:
        """Partition events into groups based on tags for swimlane layout.

        Args:
            events: List of Event objects to partition.
            tag_order: Ordered list of tag names to create groups for.
            mode: Grouping mode - "FIRST_MATCH" stops at first matching tag,
                other modes may match multiple groups.

        Returns:
            Tuple containing:
                - dict: Mapping of tag names to lists of events
                - list: Ungrouped events that don't match any tag

        Note:
            Handles both string tags and Tag objects with .name attribute.
        """
        groups: dict[str, list[Any]] = {tag: [] for tag in tag_order}
        ungrouped: list[Any] = []

        for event in events:
            # Handle both list of strings or list of Tag objects
            event_tags = getattr(event, "tags", [])
            tag_names = []
            for tag in event_tags:
                if isinstance(tag, str):
                    tag_names.append(tag)
                elif hasattr(tag, "name"):
                    tag_names.append(tag.name)

            matched = False
            for tag in tag_order:
                if tag in tag_names:
                    groups[tag].append(event)
                    matched = True
                    if mode == "FIRST_MATCH":
                        break

            if not matched:
                ungrouped.append(event)

        return groups, ungrouped

    def _clear_duplicates(self) -> None:
        """Remove all duplicate event items from the scene.

        Note:
            Duplicate items are created during grouping mode transitions
            and must be cleaned up to prevent visual artifacts.
        """
        if (
            not hasattr(self, "_duplicate_event_items")
            or not self._duplicate_event_items
        ):
            return

        for item in self._duplicate_event_items:
            if item.scene() == self.graphics_scene:
                self.graphics_scene.removeItem(item)
        self._duplicate_event_items.clear()

    def _repack_grouped_events(self) -> None:
        """Repack events using swimlane layout with band grouping.

        Organizes events into horizontal bands based on tag grouping configuration.
        Each band represents a tag group, with events positioned within their band
        to avoid overlaps. The layout follows: Band → Events → Band → Events...

        Note:
            This method is performance-critical and processes all events.
            Events are sorted by date before packing for optimal layout.
            Duplicate items are cleared before repacking to prevent visual issues.
        """
        self._lane_packer.scale_factor = self.scale_factor * self._current_zoom
        # Sort events by date first for proper packing
        self.events.sort(key=lambda e: e.date_sort_key())

        # Build map of existing items (now clean of duplicates)
        event_items: dict[str, EventItem] = {}
        drop_lines = self._drop_lines
        for item in self.graphics_scene.items():
            if isinstance(item, EventItem):
                event_items[item.event.id] = item

        # 1. Partition events
        groups, ungrouped = self._partition_events(
            self.events, self._grouping_tag_order, self._grouping_mode
        )

        current_y = float(self.RULER_HEIGHT + 10 + self._recurrence_content_inset())
        placed_event_ids: set[str] = set()

        # 2. Position tag group bands and their events
        current_y = self._position_tag_group_events(
            groups, event_items, drop_lines, placed_event_ids, current_y
        )

        # 3. Position "All Events" group
        current_y = self._position_all_events_group(
            event_items, drop_lines, placed_event_ids, current_y
        )

        # Update scene rect
        current_rect = self.graphics_scene.sceneRect()
        self.graphics_scene.setSceneRect(
            current_rect.x(), 0, current_rect.width(), current_y + 100
        )

        # Update label overlay to reflect new band positions
        self._update_label_overlay()

    def _position_tag_group_events(
        self,
        groups: dict,
        event_items: dict,
        drop_lines: dict[str, QGraphicsLineItem],
        placed_event_ids: set[str],
        current_y: float,
    ) -> float:
        """Positions events within their tag group bands.

        Iterates through each configured tag group, positions its band header,
        and lays out contained events using the lane packer.

        Args:
            groups: Mapping of tag name to list of events in that group.
            event_items: Mapping of event ID to its EventItem scene item.
            drop_lines: Mapping of event ID to its drop-line scene item.
            placed_event_ids: Set tracking which event IDs have been placed
                (mutated in place to support duplicate detection).
            current_y: Starting Y coordinate for placement.

        Returns:
            Updated current_y after all tag groups are positioned.

        """
        for tag in self._grouping_tag_order:
            events_in_group = groups[tag]
            band = self._band_manager.get_band(tag) if self._band_manager else None

            if not band:
                continue

            # Position Band
            band.setY(current_y)
            band.setVisible(True)
            band_height = band.get_height()
            current_y += band_height + 40

            # If band is collapsed, hide events and skip space
            if band.is_collapsed:
                for event in events_in_group:
                    if event.id in event_items:
                        event_items[event.id].setVisible(False)
                        if event.id in drop_lines:
                            drop_lines[event.id].setVisible(False)
                continue

            # Band is expanded - pack and show events
            if events_in_group:
                layout_map, lane_heights = self._pack_group_events(
                    events_in_group, "tag:" + tag
                )

                for event in events_in_group:
                    if event.id not in event_items:
                        continue

                    # Choose item: Original or Duplicate
                    if event.id in placed_event_ids:
                        item = EventItem(
                            event,
                            self.scale_factor,
                            presentation=event_items[event.id].timing_presentation,
                        )
                        item.on_drag_complete = self._on_event_drag_complete
                        item.on_drag_start = self.movement.begin
                        item.on_drag_preview = self.movement.preview
                        self.graphics_scene.addItem(item)
                        self._duplicate_event_items.append(item)
                    else:
                        item = event_items[event.id]
                        placed_event_ids.add(event.id)

                    lane_idx = layout_map[event.id]
                    item.setData(0, "tag:" + tag)

                    # Calculate Y offset within group
                    y_offset = 0
                    for i in range(lane_idx):
                        y_offset += lane_heights[i] + self._lane_packer.LANE_PADDING

                    item.set_zoom(self._current_zoom)
                    item.setY(current_y + y_offset)
                    item.setVisible(True)
                    item._initial_y = current_y + y_offset

                    # Update drop lines - only for the item we are using now
                    if event.id in drop_lines and item == event_items[event.id]:
                        line = drop_lines[event.id]
                        line.setVisible(True)
                        line.setLine(item.x(), -self.RULER_HEIGHT, item.x(), item.y())

                # Advance current_y by group height
                total_group_height = 0
                if lane_heights:
                    total_group_height = (
                        sum(lane_heights)
                        + (len(lane_heights) - 1) * self._lane_packer.LANE_PADDING
                    )

                current_y += total_group_height + 20
            else:
                current_y += 10

        return current_y

    def _position_all_events_group(
        self,
        event_items: dict,
        drop_lines: dict[str, QGraphicsLineItem],
        placed_event_ids: set[str],
        current_y: float,
    ) -> float:
        """Positions the 'All Events' summary group.

        Shows all events in a combined band: ungrouped events use their original
        EventItem, while previously-grouped events use duplicate instances.

        Args:
            event_items: Mapping of event ID to its EventItem scene item.
            drop_lines: Mapping of event ID to its drop-line scene item.
            placed_event_ids: Set of event IDs already placed in tag groups.
            current_y: Starting Y coordinate for placement.

        Returns:
            Updated current_y after the "All Events" group is positioned.

        """
        current_y += 20

        all_events_band = None
        if self._band_manager:
            all_events_band = self._band_manager.get_band(self.ALL_EVENTS_GROUP_NAME)

        if not all_events_band:
            logger.warning(f"Band for '{self.ALL_EVENTS_GROUP_NAME}' not found")
        else:
            all_events_band.setY(current_y)
            all_events_band.setVisible(True)
            band_height = all_events_band.get_height()
            current_y += band_height + 40

        grouped_event_ids = placed_event_ids

        if all_events_band and all_events_band.is_collapsed:
            for event in self.events:
                if event.id not in grouped_event_ids and event.id in event_items:
                    event_items[event.id].setVisible(False)
                    if event.id in drop_lines:
                        drop_lines[event.id].setVisible(False)
        else:
            layout_map, lane_heights = self._pack_group_events(self.events, "all")

            for event in self.events:
                lane_idx = layout_map[event.id]
                y_offset = sum(lane_heights[:lane_idx]) + (
                    lane_idx * self._lane_packer.LANE_PADDING
                )

                target_y = current_y + y_offset

                if event.id in grouped_event_ids:
                    duplicate_item = EventItem(
                        event,
                        self.scale_factor,
                        presentation=event_items[event.id].timing_presentation,
                    )
                    duplicate_item.on_drag_complete = self._on_event_drag_complete
                    duplicate_item.on_drag_start = self.movement.begin
                    duplicate_item.on_drag_preview = self.movement.preview
                    self.graphics_scene.addItem(duplicate_item)
                    self._duplicate_event_items.append(duplicate_item)
                    duplicate_item.setData(0, "all")
                    self._position_event_item(duplicate_item, target_y)
                elif event.id in event_items:
                    item = event_items[event.id]
                    item.setData(0, "all")
                    self._position_event_item(item, target_y, drop_lines)

            if lane_heights:
                current_y += sum(lane_heights) + (
                    len(lane_heights) * self._lane_packer.LANE_PADDING
                )

        return current_y

    def _accept_standard_layout(
        self, lanes: dict[str, int], heights: list[int]
    ) -> None:
        """Publish history only after the scene has accepted the current result."""
        self._lane_history.stage("standard", lanes, heights)
        self._lane_history.commit()

    def _pack_group_events(
        self, events: list[Event], scope: str
    ) -> tuple[dict[str, int], list[int]]:
        """Stage occurrence-local history until the entire grouped pass succeeds."""
        lanes, heights = self._lane_packer.pack_events(
            events, self._lane_history.snapshot(scope), items=self._event_items
        )
        self._lane_history.stage(scope, lanes, heights)
        return lanes, heights

    def compact_lanes(self) -> None:
        """Deliberately reclaim row space without changing authored state or time."""
        self._lane_history.clear()
        self.repack_events()

    def fit_all(self) -> None:
        """Fits the view to encompass all event items, playhead, and current time line.

        Adds a 10% margin on the sides.
        """
        dates = []

        # 1. Collect dates from Events (including their full duration)
        if self._placed_event_sources():
            for event in self._placed_event_sources():
                # Include start date
                dates.append(event.require_date())
                # Include end date if event has duration
                if event.lore_duration is not None and event.lore_duration > 0:
                    dates.append(event.require_date() + event.lore_duration)

        # 2. Include Playhead
        # Playhead is always present
        dates.append(self.get_playhead_time())

        # 3. Include Current Time Line if visible
        if self._current_time_line.isVisible():
            dates.append(self.get_current_time())

        if not dates:
            return

        min_date = min(dates)
        max_date = max(dates)

        logger.info(f"Fit All: Range [{min_date}, {max_date}]")

        # Handle single point or zero range
        if min_date == max_date:
            min_date -= 10
            max_date += 10

        # Add margin
        margin = (max_date - min_date) * 0.1
        if margin == 0:
            margin = 10

        # Calculate range in lore date units WITH margin
        date_range_with_margin = (max_date + margin) - (min_date - margin)

        # 4. Fit Horizontal Only
        viewport_width = self.viewport().width()
        if viewport_width > 0 and date_range_with_margin > 0:
            # We need: viewport_width = date_range * (scale_factor * zoom)
            # So: zoom = viewport_width / (date_range * scale_factor)
            required_zoom = viewport_width / (
                date_range_with_margin * self.scale_factor
            )

            # Enforce limits
            required_zoom = max(self.MIN_ZOOM, min(required_zoom, self.MAX_ZOOM))

            # Apply zoom (this updates scale_factor and repack)
            self._apply_zoom(required_zoom)

            # Center on the date range (now in scene coords with new scale)
            center_date = (min_date - margin + max_date + margin) / 2
            center_x = center_date * self.scale_factor
            vh = self.viewport().height()
            scene_top = self.graphics_scene.sceneRect().top()

            self._set_horizontal_window(center_date)
            self.centerOn(center_x, scene_top + vh / 2)

            # Explicitly ensure we are at the top
            self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Handles mouse wheel events for zooming with zoom-to-cursor behavior. Zooms
        in/out centered on the mouse position with min/max limits.

        Args:
            event: QWheelEvent containing wheel delta and position.

        """
        zoom_in = 1.25
        zoom_out = 1 / zoom_in
        factor = zoom_in if event.angleDelta().y() > 0 else zoom_out

        # Calculate new zoom level
        new_zoom = self._current_zoom * factor

        # Enforce zoom limits
        if new_zoom < self.MIN_ZOOM:
            factor = self.MIN_ZOOM / self._current_zoom
            new_zoom = self.MIN_ZOOM
        elif new_zoom > self.MAX_ZOOM:
            factor = self.MAX_ZOOM / self._current_zoom
            new_zoom = self.MAX_ZOOM

        # Only zoom if within limits
        if factor != 1.0:
            cursor_pos = event.position().toPoint()
            scene_under_cursor = self.mapToScene(cursor_pos)

            # Set anchor to mouse position to zoom towards/away from it
            old_anchor = self.transformationAnchor()
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

            try:
                # Apply zoom
                self.scale(factor, 1.0)
                self._current_zoom = new_zoom

                # Preserve the event's scene coordinate explicitly. Qt's
                # AnchorUnderMouse depends on the live system cursor and is not
                # deterministic for synthetic wheel input.
                shifted_scene_point = self.mapToScene(cursor_pos)
                cursor_shift = scene_under_cursor.x() - shifted_scene_point.x()
                target_center_date = (
                    self._visible_center_date() + cursor_shift / self.scale_factor
                )
                self._set_horizontal_window(target_center_date)

                # Update playhead zoom
                self._playhead.set_zoom(new_zoom * self.scale_factor)

                # Repack on new zoom
                self.repack_events()
            finally:
                # Restore original anchor
                self.setTransformationAnchor(old_anchor)

    def update_event_preview(self, event_data: dict) -> None:
        """Updates the visual representation of an event in real-time.

        Args:
            event_data: dictionary containing transient event state.

        """
        event_id = event_data.get("id")
        if not event_id:
            return

        # Find the item
        # Find the item
        found_item = next(
            (
                item
                for item in self.graphics_scene.items()
                if isinstance(item, EventItem) and item.event.id == event_id
            ),
            None,
        )

        if not found_item:
            return

        # Update Event Object Shallowly
        # Note: We are modifying the live object in the scene.
        # Discarding needs to revert this.
        # Ideally, we should update visual properties without mutating the object,
        # or accept that the object is mutable and "Discard" reloads from DB.
        # Since "Discard" reloads, mutating here is fine for preview.

        if "name" in event_data:
            found_item.event.name = event_data["name"]
        if "lore_date" in event_data:
            found_item.event.lore_date = event_data["lore_date"]
        if "lore_duration" in event_data:
            found_item.event.lore_duration = event_data["lore_duration"]

        found_item.setToolTip(f"{found_item.event.name} ({found_item.event.lore_date})")
        self._dependencies.update_preview(
            found_item.event, EventItem._calendar_converter
        )

        # Repack to handle position/size changes
        self.repack_events()

        # Update view
        self.viewport().update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Handles mouse clicks.

        Emits 'event_selected' if an EventItem is clicked. Tracks playhead dragging.
        """
        try:
            pos = event.position().toPoint()
        except AttributeError:
            pos = event.pos()

        # Check for item at click position BEFORE calling super()
        item = self.graphics_scene.itemAt(self.mapToScene(pos), self.transform())

        # Handle click in ruler area (scrubbing)
        # Even if not directly on the playhead, clicking the ruler should move it there
        mapped_pos = self.mapToScene(pos)
        if pos.y() <= self.RULER_HEIGHT:
            self._dragging_playhead = True

            # Move playhead to clicked position
            # We want to use the scene X coordinate directly for the move
            scene_x = self._manual_playhead_time(mapped_pos.x()) * self.scale_factor
            self._playhead.setPos(scene_x, 0)
            self._on_playhead_moved(scene_x)

            # Start drag relative to this new position
            self._drag_start_pos = pos
            self._playhead_start_x = scene_x

            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            event.accept()
            return

        # Handle playhead click specially to prevent scene drag mode
        if isinstance(item, PlayheadItem) and self._press_overlapping_anchor(event):
            return
        if isinstance(item, PlayheadItem):
            # Manual drag mode for playhead
            self._dragging_playhead = True
            self._drag_start_pos = pos
            self._playhead_start_x = self._playhead.x()
            # Disable scene dragging temporarily
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            event.accept()
            return

        # Standard event handling for other items
        super().mousePressEvent(event)

        if isinstance(item, EventItem):
            # Enforce single selection
            self.graphics_scene.clearSelection()
            item.setSelected(True)
            self.event_selected.emit(item.event.id)
        elif not self.graphics_scene.selectedItems():
            self.set_dependency_selection(None)

    def _press_overlapping_anchor(self, event: QMouseEvent) -> bool:
        """Let occurrence marks receive clicks through the wide playhead hit area."""
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        pos = event.position().toPoint()
        for candidate in self.items(pos):
            if not isinstance(candidate, EventItem):
                continue
            inverse, invertible = candidate.deviceTransform(
                self.viewportTransform()
            ).inverted()
            if not invertible or not candidate.contains_occurrence_anchor(
                inverse.map(QPointF(pos))
            ):
                continue
            buttons = self._playhead.acceptedMouseButtons()
            self._playhead.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            try:
                super().mousePressEvent(event)
            finally:
                self._playhead.setAcceptedMouseButtons(buttons)
            self.graphics_scene.clearSelection()
            candidate.setSelected(True)
            self.event_selected.emit(candidate.event.id)
            return True
        return False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Handles mouse movement for playhead dragging and hover states."""
        if (
            self.movement.intent is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            self.movement.move_pointer(self.mapToScene(event.position().toPoint()).x())
            event.accept()
            return
        try:
            pos = event.position().toPoint()
        except AttributeError:
            pos = event.pos()

        # Handle hover states when not dragging
        if not (hasattr(self, "_dragging_playhead") and self._dragging_playhead):
            # Check if hovering in ruler area
            in_ruler = pos.y() <= self.RULER_HEIGHT

            # Update cursor and trigger repaint if hover state changes
            if in_ruler:
                self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.viewport().unsetCursor()

            # Track hover state for playhead handle highlighting
            # Calculate playhead handle screen bounds
            playhead_time = self._playhead.get_time(self.scale_factor)
            playhead_scene_x = playhead_time * self.scale_factor
            playhead_screen_pos = self.mapFromScene(playhead_scene_x, 0)
            px = playhead_screen_pos.x()

            # Create rect for the handle: width = PLAYHEAD_HANDLE_WIDTH, height = handle total height
            hw = self.PLAYHEAD_HANDLE_WIDTH / 2
            hh = self.PLAYHEAD_HANDLE_RECT_HEIGHT + self.PLAYHEAD_HANDLE_TRI_HEIGHT
            handle_rect = QRectF(px - hw, 0, self.PLAYHEAD_HANDLE_WIDTH, hh)

            # Increase hit area slightly for hover feeling
            handle_rect.adjust(-5, 0, 5, 0)

            was_hovered = getattr(self, "_playhead_hovered", False)
            is_hovered = handle_rect.contains(pos)

            if was_hovered != is_hovered:
                self._playhead_hovered = is_hovered
                # Trigger a ruler repaint
                self.viewport().update(0, 0, self.viewport().width(), self.RULER_HEIGHT)

            self._ruler_hovered = in_ruler

        if hasattr(self, "_dragging_playhead") and self._dragging_playhead:
            # Manual playhead drag
            try:
                pos = event.position().toPoint()
            except AttributeError:
                pos = event.pos()

            # Calculate drag delta in scene coordinates
            delta_x = pos.x() - self._drag_start_pos.x()
            # Convert to scene space (account for zoom)
            scene_delta = delta_x / self._current_zoom

            # Update playhead position
            candidate_x = self._playhead_start_x + scene_delta
            new_x = self._manual_playhead_time(candidate_x) * self.scale_factor
            self._playhead.setPos(new_x, 0)

            # Notify view of position change
            self._on_playhead_moved(new_x)

            event.accept()
            return

        # Standard move handling
        super().mouseMoveEvent(event)
        grabber = self.graphics_scene.mouseGrabberItem()
        if isinstance(grabber, EventItem) and grabber._is_dragging:
            self._dependencies.update_preview(
                grabber.event, EventItem._calendar_converter
            )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Handles mouse release.

        Emits playhead_time_changed if playhead was dragged.
        """
        if hasattr(self, "_dragging_playhead") and self._dragging_playhead:
            # Restore drag mode
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

            # Emit final authoritative signal with rounded playhead time
            new_time = self._manual_playhead_time(self._playhead.x())
            self.playhead_time_changed.emit(new_time)
            self._dragging_playhead = False

            # Persist the new time on release
            settings = QSettings()
            settings.setValue("timeline/playhead_time", new_time)

            event.accept()
            return

        # Standard release handling
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Escape cancels the current event movement without changing navigation."""
        if event.key() == Qt.Key.Key_Escape and (
            self.movement.intent is not None or self.movement.awaiting_review
        ):
            self.movement.cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def focus_event(self, event_id: str) -> None:
        """Centers the view on the specified event."""
        # Enforce single selection
        self.graphics_scene.clearSelection()
        recurring = next(
            (
                event
                for event in self._recurring_events
                if event.id == event_id and event.lore_date is not None
            ),
            None,
        )
        if recurring is not None:
            self.center_on_date(recurring.require_date())
            self.recurrence_strip.set_selected_event(event_id)
            self.recurrence_strip.schedule()
            return

        for item in self.graphics_scene.items():
            if isinstance(item, EventItem) and item.event.id == event_id:
                self._set_horizontal_window(item.event.require_date())
                self.centerOn(item.x(), item.sceneBoundingRect().center().y())
                item.setSelected(True)
                return

    def center_on_date(self, date: float) -> None:
        """Rebase the local navigation window around an arbitrary lore date."""
        self._set_horizontal_window(date)

    def _placed_event_sources(self) -> list[Event]:
        """Use authored dates for navigation, never expand a series to fit history."""
        return sorted(
            [
                *self.events,
                *(
                    event
                    for event in self._recurring_events
                    if event.lore_date is not None
                ),
            ],
            key=lambda event: event.date_sort_key(),
        )

    def _recurrence_content_inset(self) -> int:
        """Reserve marker space without shifting lanes across zoom thresholds."""
        return RecurrenceStrip.HEIGHT if self._recurring_events else 0

    def _apply_zoom(self, zoom_level: float) -> None:
        """Applies a zoom level and updates related state.

        Args:
            zoom_level: The zoom level to apply.

        """
        self.movement.cancel()
        center_date = self._visible_center_date()
        self.setTransform(QTransform().scale(zoom_level, 1.0))
        self._current_zoom = zoom_level
        self._set_horizontal_window(center_date)
        self._playhead.set_zoom(zoom_level * self.scale_factor)
        self.repack_events()

    def _setup_ruler_fonts(self, painter: QPainter) -> tuple[QFont, QFont]:
        """Sets up major and minor fonts for the ruler."""
        major_font = QFont(painter.font())
        major_font.setPointSize(9)
        major_font.setBold(True)

        minor_font = QFont(painter.font())
        minor_font.setPointSize(8)
        minor_font.setBold(False)
        return major_font, minor_font

    def _position_event_item(
        self,
        item: EventItem,
        y: float,
        drop_lines: dict[str, QGraphicsLineItem] | None = None,
    ) -> None:
        """Positions an event item and updates its associated drop line."""
        item.set_zoom(self._current_zoom)
        item.setY(y)
        item.setVisible(True)
        item._initial_y = y

        if drop_lines and item.event.id in drop_lines:
            line = drop_lines[item.event.id]
            line.setLine(item.x(), -self.RULER_HEIGHT, item.x(), item.y())
            line.setVisible(True)

    def start_playback(self) -> None:
        """Starts automatic playhead advancement."""
        if not self._playback_timer.isActive():
            self._playback_timer.start(self._playback_interval)

    def stop_playback(self) -> None:
        """Stops automatic playhead advancement."""
        self._playback_timer.stop()
        self.save_state()

    def save_state(self) -> None:
        """Saves current state (playhead time) to settings."""
        settings = QSettings()
        time = self._playhead.get_time(self.scale_factor)
        settings.setValue("timeline/playhead_time", time)

    def is_playing(self) -> bool:
        """Returns whether playback is currently active.

        Returns:
            bool: True if playing, False otherwise.

        """
        return self._playback_timer.isActive()

    def set_playhead_time(
        self, time: float, navigation_context: dict[str, Any] | None = None
    ) -> None:
        """Move the viewing coordinate while keeping context pending until accepted."""
        self.time_indicators.queue(navigation_context or {}, time)
        self._programmatic_time_change = True
        try:
            self._playhead.set_time(time, self.scale_factor)
        finally:
            self._programmatic_time_change = False
        self.playhead_time_changed.emit(time)
        self.update_events_temporal_state()

    def get_playhead_time(self) -> float:
        """Gets the current playhead time position.

        Returns:
            float: The current time in lore_date units.

        """
        return self._playhead.get_time(self.scale_factor)

    def step_forward(self) -> None:
        """Steps the playhead forward by the playback step amount."""
        current_time = self.get_playhead_time()
        new_time = current_time + self._playback_step
        self.set_playhead_time(new_time)

    def step_backward(self) -> None:
        """Steps the playhead backward by the playback step amount."""
        current_time = self.get_playhead_time()
        new_time = current_time - self._playback_step
        self.set_playhead_time(new_time)

    def _advance_playhead(self) -> None:
        """Internal method called by timer to advance playhead during playback."""
        self.step_forward()

    def set_current_time(self, time: float) -> None:
        """Sets the current time line to a specific time position. This represents the
        "now" of the world, distinct from the playhead.

        Args:
            time: The time in lore_date units.

        """
        self._current_time_line.set_time(time, self.scale_factor)
        self._current_time_line.show()  # Make visible when explicitly set
        self.current_time_changed.emit(time)

    def get_current_time(self) -> float:
        """Gets the current time position.

        Returns:
            float: The current time in lore_date units.

        """
        return self._current_time_line.get_time(self.scale_factor)

    def update_events_temporal_state(self) -> None:
        """Updates all events' temporal state based on the current playhead time.

        Marks events as future or past based on their lore_date relative to the
        playhead position.
        """
        playhead_time = self.get_playhead_time()
        from src.core.temporal_anchors import resolve_event_anchors

        context = getattr(self, "_temporal_context", None)
        if context is not None:
            anchors = context.anchors()
        else:
            anchors = self._standalone_anchors
            if anchors is None:
                anchors = resolve_event_anchors(
                    self.events, EventItem._calendar_converter
                )

        # Iterate through all EventItems in the scene
        for item in self.graphics_scene.items():
            if isinstance(item, EventItem):
                # Determine temporal state
                from src.core.temporal_anchors import event_position_at

                is_future, is_past = event_position_at(
                    item.event, playhead_time, item._calendar_converter, anchors
                )

                # Update the item's temporal state
                item.set_temporal_state(is_future=is_future, is_past=is_past)

    def set_temporal_context(self, context: Any) -> None:
        """Use complete world endpoints even when some Events are unplaced."""
        self._temporal_context = context
        self.set_events(context.view_events())
        self.update_events_temporal_state()

    def scoped_events(self, events: list[Event]) -> list[Event]:
        """Return the events to show using the complete chronology as input."""
        return [
            event
            for event in events
            if event.id in self._history_reveal
            or self._authoring_scope.matches(event.tags)
        ]

    def set_authoring_scope(self, scope: AuthoringScope) -> None:
        """Apply a presentation scope while retaining the canonical event set."""
        if scope == self._authoring_scope:
            return
        self._authoring_scope = scope
        self._history_reveal = frozenset()
        self.set_events(self._scope_source_events, preserve_playhead=True)
        self.update_band_metadata()

    def reveal_history(self, event_ids: frozenset[str]) -> None:
        """Temporarily show selected canonical events in the current scope."""
        if event_ids != self._history_reveal:
            self._history_reveal = event_ids
            self.set_events(self._scope_source_events, preserve_playhead=True)
            self.update_band_metadata()

    def unplaced_event_ids(self) -> frozenset[str]:
        """Return displayed Events with no resolved Timeline position."""
        return frozenset(event.id for event in getattr(self, "_unplaced_events", ()))

    # -------------------------------------------------------------------------
    # Timeline Grouping Methods (Milestone 3)
    # -------------------------------------------------------------------------

    def set_data_provider(self, provider: Any) -> None:
        """Set the data provider for timeline grouping features.

        The provider should implement methods:
        - get_group_metadata(tag_order, date_range) -> list of metadata dicts
        - get_events_for_group(tag_name, date_range) -> list of Event objects

        Args:
            provider: Object implementing the data provider interface

        """
        self._data_provider = provider

        # Initialize band manager if not already done
        if self._band_manager is None and provider is not None:
            band_manager = GroupBandManager(
                self.graphics_scene,
                get_group_metadata_callback=provider.get_group_metadata,
                get_events_for_group_callback=provider.get_events_for_group,
                parent=self,
            )
            self._band_manager = band_manager

            # Connect band manager signals
            band_manager.band_expanded.connect(self._on_band_expanded)
            band_manager.band_collapsed.connect(self._on_band_collapsed)
            band_manager.tag_color_change_requested.connect(
                self._on_tag_color_change_requested
            )
            band_manager.tag_rename_requested.connect(self._on_tag_rename_requested)
            band_manager.remove_from_grouping_requested.connect(
                self._on_remove_from_grouping_requested
            )

            logger.info("Group band manager initialized with data provider")

    def set_grouping_config(self, tag_order: list, mode: str = "DUPLICATE") -> None:
        """Set the timeline grouping configuration.

        Args:
            tag_order: List of tag names to group by
            mode: Grouping mode ("DUPLICATE" or "FIRST_MATCH")

        """
        self.movement.cancel()
        if self._band_manager is None:
            logger.warning("Cannot set grouping: band manager not initialized")
            return

        # Get visible date range for filtering
        date_range = self._get_visible_date_range()

        # Store config for layout logic
        self._grouping_tag_order = tag_order
        self._grouping_mode = mode

        # Automatically append "All events" group to tag order
        tag_order_with_all = tag_order.copy()
        if self.ALL_EVENTS_GROUP_NAME not in tag_order_with_all:
            tag_order_with_all.append(self.ALL_EVENTS_GROUP_NAME)

        # Update band manager with extended tag order
        self._band_manager.set_grouping_config(tag_order_with_all, date_range)

        # Trigger layout update to include bands
        self.repack_events()

        # Scroll to top to ensure bands are visible
        self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())

        logger.info(f"Grouping set: {len(tag_order)} tags, mode={mode}")

    def clear_grouping(self) -> None:
        """Clear all timeline grouping bands."""
        if self._band_manager is not None:
            self._band_manager.clear_bands()
        # Reset grouping state
        self._grouping_tag_order = []
        # Clear label overlay
        self._label_overlay.clear_labels()
        # Trigger repack to restore standard layout
        self.repack_events()
        logger.info("Grouping cleared")

    def update_band_metadata(self) -> None:
        """Update metadata for all bands (counts, dates)."""
        if self._band_manager is not None:
            date_range = self._get_visible_date_range()
            self._band_manager.update_band_metadata(date_range)

    def _get_visible_date_range(self) -> tuple | None:
        """Get the currently visible date range in the viewport.

        Returns:
            tuple: (start_date, end_date) or None

        """
        try:
            viewport_rect = self.viewport().rect()
            left_scene = self.mapToScene(viewport_rect.topLeft())
            right_scene = self.mapToScene(viewport_rect.topRight())

            start_date = left_scene.x() / self.scale_factor
            end_date = right_scene.x() / self.scale_factor

            return (start_date, end_date)
        except Exception as e:
            logger.warning(f"Could not calculate visible date range: {e}")
            return None

    def _on_band_expanded(self, tag_name: str) -> None:
        """Handle band expansion.

        Args:
            tag_name: The tag name that was expanded

        """
        # Repack events to update positions and show events in this group
        self.repack_events()

    def _on_band_collapsed(self, tag_name: str) -> None:
        """Handle band collapse.

        Args:
            tag_name: The tag name that was collapsed

        """
        # Repack events to update positions and hide events in this group
        self.repack_events()

    def _update_label_overlay(self) -> None:
        """Update the label overlay positions to match current band positions.

        This should be called after bands are repositioned (e.g., after repack_events,
        band expand/collapse).
        """
        if not self._band_manager or not self._grouping_tag_order:
            self._label_overlay.clear_labels()
            return

        # Collect label data from bands
        # Include both user-selected tags and "All events"
        labels = []
        all_tags = list(self._grouping_tag_order) + [self.ALL_EVENTS_GROUP_NAME]

        for tag in all_tags:
            band = self._band_manager.get_band(tag)
            if band and band.isVisible():
                # Convert scene Y to view Y
                band_scene_y = band.y()
                band_view_pos = self.mapFromScene(0, band_scene_y)

                # Adjust for overlay widget's starting position
                # (overlay starts at RULER_HEIGHT in viewport)
                y_in_overlay = band_view_pos.y() - self.RULER_HEIGHT

                labels.append(
                    {
                        "tag_name": tag,
                        "y_pos": y_in_overlay,
                        "color": band._color.name(),
                        "is_collapsed": band.is_collapsed,
                    }
                )

        self._label_overlay.set_labels(labels)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        """Handle scroll events to update label positions."""
        super().scrollContentsBy(dx, dy)

        # Update label positions when scrolling vertically
        if dy != 0:
            self._update_label_overlay()
        if dx != 0:
            self._maybe_rebase_horizontal_window()

    def _visible_center_date(self) -> float:
        """Return the lore date currently centered in the viewport."""
        center = self.viewport().rect().center()
        return self.mapToScene(center).x() / self.scale_factor

    def _horizontal_window_width(self) -> float:
        """Return the local navigation width in scene coordinates."""
        zoom = max(abs(self.transform().m11()), self.MIN_ZOOM)
        visible_scene_width = max(1, self.viewport().width()) / zoom
        return visible_scene_width * self.HORIZONTAL_WINDOW_VIEWPORTS

    def _set_horizontal_window(self, center_date: float) -> None:
        """Center the zoom-relative navigation window without moving content."""
        if self._horizontal_rebase_in_progress:
            return

        center_x = center_date * self.scale_factor
        center_y = self.mapToScene(self.viewport().rect().center()).y()
        width = self._horizontal_window_width()
        current_rect = self.graphics_scene.sceneRect()
        height = current_rect.height() if current_rect.height() > 0 else 200.0

        self._horizontal_rebase_in_progress = True
        try:
            self.graphics_scene.setSceneRect(
                center_x - width / 2,
                current_rect.y(),
                width,
                height,
            )
            self.centerOn(center_x, center_y)
            self._horizontal_window_initialized = True
        finally:
            self._horizontal_rebase_in_progress = False

    def _maybe_rebase_horizontal_window(self) -> None:
        """Rebase local navigation near an edge when no thumb drag is active."""
        if (
            self._horizontal_rebase_in_progress
            or not self._horizontal_window_initialized
            or self.horizontalScrollBar().isSliderDown()
        ):
            return

        rect = self.graphics_scene.sceneRect()
        if rect.width() <= 0:
            return
        center_x = self.mapToScene(self.viewport().rect().center()).x()
        position = (center_x - rect.left()) / rect.width()
        if (
            position <= self.HORIZONTAL_REBASE_MARGIN
            or position >= 1.0 - self.HORIZONTAL_REBASE_MARGIN
        ):
            self._set_horizontal_window(center_x / self.scale_factor)

    def _on_horizontal_slider_released(self) -> None:
        """Rebase a thumb-selected edge only after the user releases it."""
        self._maybe_rebase_horizontal_window()

    def _on_tag_color_change_requested(self, tag_name: str) -> None:
        """Handle tag color change request.

        Args:
            tag_name: The tag name to change color for

        """

        # TODO: Show color picker dialog and update tag color
        # This should be handled by the main window/controller
        # For now, just log
        # For now, just log

    def _on_tag_rename_requested(self, tag_name: str) -> None:
        """Handle tag rename request.

        Args:
            tag_name: The tag name to rename

        """

        # TODO: Show rename dialog
        # This should be handled by the main window/controller
        # This should be handled by the main window/controller

    def _on_remove_from_grouping_requested(self, tag_name: str) -> None:
        """Handle request to remove a tag from grouping.

        Args:
            tag_name: The tag name to remove

        """

        # TODO: Update grouping configuration to exclude this tag
        # This should be handled by the main window/controller
        # This should be handled by the main window/controller

    def _update_scene_rect_from_events(self, sorted_events: list[Event]) -> None:
        """Updates the scene rectangle based on event bounds."""
        # Calculate content bounds (Events + Playhead + Current Time)
        min_date = sorted_events[0].require_date()
        max_date = sorted_events[-1].require_date()

        # Include playhead
        ph_time = self.get_playhead_time()
        min_date = min(min_date, ph_time)
        max_date = max(max_date, ph_time)

        # Include current time if visible
        if self._current_time_line.isVisible():
            ct_time = self.get_current_time()
            min_date = min(min_date, ct_time)
            max_date = max(max_date, ct_time)

        center_date = (
            self._visible_center_date()
            if self._horizontal_window_initialized
            else (min_date + max_date) / 2
        )

        # Y bounds - inspect items to find max Y
        max_y_found = 60.0
        for item in self.graphics_scene.items():
            if isinstance(item, EventItem):
                max_y_found = max(max_y_found, item.y())

        max_y = max_y_found + self.LANE_HEIGHT + 40
        min_y = 0

        current_rect = self.graphics_scene.sceneRect()
        self.graphics_scene.setSceneRect(
            current_rect.x(), min_y, current_rect.width(), max_y - min_y
        )
        self._set_horizontal_window(center_date)

    def _update_scene_rect_default(self) -> None:
        """Set a local scene rectangle when no events are present."""
        center_date = (
            self._visible_center_date()
            if self._horizontal_window_initialized
            else self.get_playhead_time()
        )

        # Default height
        max_y = 200
        min_y = 0

        current_rect = self.graphics_scene.sceneRect()
        self.graphics_scene.setSceneRect(
            current_rect.x(), min_y, current_rect.width(), max_y - min_y
        )
        self._set_horizontal_window(center_date)

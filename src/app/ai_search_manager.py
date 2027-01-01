"""AISearchManager - Handles AI search and semantic indexing for MainWindow.

This module contains all AI search and semantic indexing functionality extracted
from MainWindow to reduce its size and improve maintainability.
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Q_ARG, QObject, QSettings, Qt, QThread, QTimer, Slot
from PySide6.QtWidgets import QMessageBox

from src.app.constants import (
    AI_SEARCH_THREAD_SHUTDOWN_MS,
    WINDOW_SETTINGS_APP,
    WINDOW_SETTINGS_KEY,
)
from src.app.qt_invocation import invoke_queued
from src.core.ai_generation import AIGenerationPreferences
from src.core.authoring_scope import AuthoringScope
from src.core.command import CommandResult
from src.core.logging_config import get_logger
from src.services.local_settings import write_ai_preferences
from src.services.semantic_search_worker import SemanticSearchWorker
from src.services.task_template_catalog import TaskTemplateCatalog

if TYPE_CHECKING:
    from src.app.main_window import MainWindow

logger = get_logger(__name__)


@dataclass(frozen=True)
class _PreferenceWrite:
    command_id: str
    edits: dict[str, Any]
    values: dict[str, Any]


class AISearchManager(QObject):
    """Manages AI search and semantic indexing operations for the MainWindow.

    This class encapsulates all functionality related to:
    - AI settings dialog management
    - Semantic search queries
    - Search index rebuilding
    - Search result handling
    - Index status monitoring
    """

    def __init__(self, main_window: "MainWindow") -> None:
        """Initialize the AISearchManager.

        Args:
            main_window: Reference to the MainWindow instance.

        """
        super().__init__()
        self.index_excluded_attributes: list[str] = []

        self.window = main_window
        self._task_template_catalog = TaskTemplateCatalog()
        self._saved_ai: dict[str, Any] | None = None
        self._ai_edits: dict[str, Any] = {}
        self._ai_write: _PreferenceWrite | None = None
        self._rendered_ai: AIGenerationPreferences | None = None
        self._ai_loading = False
        self._ai_writable = False
        self._ai_waiting_for_snapshot = False
        self._ai_retried = False
        self._ai_recovery_pending = False
        self._close_after_ai_save: Callable[[], object] | None = None
        self.submit_ai_preferences: (
            Callable[[dict[str, Any], dict[str, Any]], str | None] | None
        ) = None
        self.refresh_ai_preferences: Callable[[], None] | None = None
        self._search_thread: QThread | None = None
        self._search_worker: SemanticSearchWorker | None = None
        self._scope = AuthoringScope()
        self._search_scope = self._scope
        self._search_db_path = ""
        self._search_obsolete = False
        self._last_search: tuple[str, str, int] | None = None
        self._repeat_search = False
        self._index_jobs: set[tuple[str, str]] = set()
        worker = getattr(self.window, "worker", None)
        if worker is not None:
            worker.index_job_state.connect(
                self.on_index_job_state, Qt.ConnectionType.QueuedConnection
            )
        self._preference_save_timer = QTimer(self)
        self._preference_save_timer.setSingleShot(True)
        self._preference_save_timer.setInterval(500)
        self._preference_save_timer.timeout.connect(
            self._save_current_world_preferences
        )
        for editor_name in ("entity_editor", "event_editor"):
            editor = getattr(self.window, editor_name, None)
            generator = getattr(editor, "llm_generator", None)
            if generator is not None:
                generator.preferences_changed.connect(self.on_ai_preferences_edited)

    def _settings_form(self) -> Any:
        """Return the embedded status view without using it as preference storage."""
        from src.gui.widgets.settings_center import SettingsCenter

        settings = getattr(
            getattr(self.window, "app_coordinator", None), "settings", None
        )
        view = getattr(settings, "view", None)
        if isinstance(view, SettingsCenter):
            return view.ai
        return getattr(self.window, "ai_settings_dialog", None)

    @Slot()
    def show_ai_settings_dialog(self) -> None:
        """Reveal AI configuration in the shared Settings Center."""
        self.window.app_coordinator.settings.open_settings("ai_embedding_provider")

    @Slot()
    def refresh_local_ai_settings(self, reset_embeddings: bool = True) -> None:
        """Refresh the worker provider and both editors after local AI settings change."""
        logger.info("AI settings saved — propagating refresh")
        if hasattr(self.window, "worker") and self.window.worker:
            invoke_queued(
                self.window.worker, "refresh_ai_settings", Q_ARG(bool, reset_embeddings)
            )
        if hasattr(self.window, "entity_editor") and hasattr(
            self.window.entity_editor, "llm_generator"
        ):
            self.window.entity_editor.llm_generator.refresh_settings()
        if hasattr(self.window, "event_editor") and hasattr(
            self.window.event_editor, "llm_generator"
        ):
            self.window.event_editor.llm_generator.refresh_settings()

    @Slot()
    def reset_world_preferences(self) -> None:
        """Drop queued values when the settings context changes worlds."""
        self._index_jobs.clear()
        if (form := self._settings_form()) is not None:
            form.set_rebuild_in_progress(False)
        self._preference_save_timer.stop()
        self._saved_ai = None
        self._ai_edits.clear()
        self._ai_write = None
        self._rendered_ai = None
        self._ai_loading = True
        self._ai_writable = False
        self._ai_waiting_for_snapshot = False
        self._ai_retried = False
        self._close_after_ai_save = None
        self._cache_saved_preferences()
        self._render_world_preferences(reset=True)

    @Slot(dict, bool)
    def on_ai_preferences_loaded(
        self, snapshot: dict[str, Any], writable: bool
    ) -> None:
        """Apply the identity-checked world snapshot overlaid with local edits."""
        self._saved_ai = snapshot.copy()
        self._ai_loading = False
        self._ai_writable = writable
        self._cache_saved_preferences()
        self._render_world_preferences()
        if self._ai_waiting_for_snapshot and writable:
            self._save_current_world_preferences()
        self._continue_close_after_ai_save()

    @Slot()
    def on_ai_preferences_unavailable(self) -> None:
        """Stop waiting for preferences when loading has failed."""
        self._ai_loading = False
        self._ai_writable = False
        self._ai_waiting_for_snapshot = False
        if self._ai_edits:
            self._schedule_ai_recovery()
        else:
            self._continue_close_after_ai_save()

    @Slot(dict)
    def on_ai_preferences_edited(self, changes: dict[str, Any]) -> None:
        """Debounce only fields edited in the generation panel."""
        self._ai_edits.update(changes)
        self._rendered_ai = None
        self._ai_retried = False
        self._preference_save_timer.start()

    def _cache_saved_preferences(self) -> None:
        settings = QSettings(WINDOW_SETTINGS_KEY, WINDOW_SETTINGS_APP)
        saved = self._saved_ai or AIGenerationPreferences().to_dict()
        write_ai_preferences(
            settings, AIGenerationPreferences.from_dict(saved).to_dict()
        )

    def _render_world_preferences(self, *, reset: bool = False) -> None:
        values = (self._saved_ai or AIGenerationPreferences().to_dict()).copy()
        if self._ai_write is not None:
            values.update(self._ai_write.edits)
        values.update(self._ai_edits)
        preferences = AIGenerationPreferences.from_dict(values)
        if preferences == self._rendered_ai:
            return
        self._rendered_ai = preferences
        templates = self._task_template_catalog.merge(preferences.custom_task_templates)
        for editor_name in ("entity_editor", "event_editor"):
            editor = getattr(self.window, editor_name, None)
            generator = getattr(editor, "llm_generator", None)
            if generator is not None:
                generator.apply_world_preferences(preferences, templates, reset=reset)

    @Slot()
    def _save_current_world_preferences(self) -> None:
        """Dispatch a database-bound patch once the active snapshot is available."""
        if not self._ai_edits or self._ai_write is not None:
            return
        if not self._ai_writable or self._saved_ai is None:
            self._ai_waiting_for_snapshot = self._ai_loading
            return
        if self.submit_ai_preferences is None:
            return
        self._ai_waiting_for_snapshot = False
        changes = {
            field: value
            for field, value in self._ai_edits.items()
            if self._saved_ai.get(field) != value
        }
        if not changes:
            self._ai_edits.clear()
            self._render_world_preferences()
            return
        values = self._saved_ai | changes
        command_id = self.submit_ai_preferences(values, self._saved_ai)
        if command_id is None:
            self._ai_waiting_for_snapshot = True
            return
        self._ai_write = _PreferenceWrite(command_id, changes, values)
        self._ai_edits.clear()

    @Slot(object)
    def on_ai_preference_command_finished(self, result: CommandResult) -> None:
        """Acknowledge this write while retaining edits made after dispatch."""
        write = self._ai_write
        if write is None or result.data.get("command_id") != write.command_id:
            return
        self._ai_write = None
        if not result.success:
            self._ai_edits = write.edits | self._ai_edits
            self._preference_save_timer.stop()
            if self._ai_retried:
                self._schedule_ai_recovery()
            else:
                self._ai_retried = True
                self._ai_waiting_for_snapshot = True
            return
        self._ai_retried = False
        self._saved_ai = write.values
        self._cache_saved_preferences()
        self._render_world_preferences()
        if self._close_after_ai_save is not None:
            self._continue_close_after_ai_save()
        elif self._ai_edits and not self._preference_save_timer.isActive():
            self._preference_save_timer.start()

    def _continue_close_after_ai_save(self) -> None:
        callback = self._close_after_ai_save
        if callback is not None and self.flush_world_preferences(callback):
            self._close_after_ai_save = None
            QTimer.singleShot(0, callback)

    @property
    def close_pending(self) -> bool:
        """Whether the window will be closed again after a preference save."""
        return self._close_after_ai_save is not None

    def flush_world_preferences(self, continuation: Callable[[], object]) -> bool:
        """Finish pending edits before the window suspends database commands."""
        self._preference_save_timer.stop()
        if not self._ai_waiting_for_snapshot and not self._ai_recovery_pending:
            self._save_current_world_preferences()
        if self._ai_write is None and not self._ai_edits:
            return True
        self._close_after_ai_save = continuation
        if self._ai_edits and not self._ai_loading and not self._ai_writable:
            self._schedule_ai_recovery()
        return False

    def _schedule_ai_recovery(self) -> None:
        """Offer a recovery decision outside the worker acknowledgement callback."""
        if not self._ai_recovery_pending:
            self._ai_recovery_pending = True
            QTimer.singleShot(0, self._resolve_ai_save_failure)

    def _resolve_ai_save_failure(self) -> None:
        if not self._ai_edits or self._ai_write is not None:
            self._ai_recovery_pending = False
            return
        retry = QMessageBox.StandardButton.Retry
        discard = QMessageBox.StandardButton.Discard
        cancel = QMessageBox.StandardButton.Cancel
        buttons = discard | cancel
        if self.refresh_ai_preferences is not None:
            buttons |= retry
        choice = QMessageBox.warning(
            self.window,
            "AI preferences could not be saved",
            "Retry saving the AI preferences, discard your changes, or keep editing.",
            buttons,
            cancel,
        )
        self._ai_recovery_pending = False
        if choice == retry and self.refresh_ai_preferences is not None:
            self._ai_retried = False
            self._ai_loading = True
            self._ai_waiting_for_snapshot = True
            self.refresh_ai_preferences()
        elif choice == discard:
            self._ai_edits.clear()
            self._ai_waiting_for_snapshot = False
            self._rendered_ai = None
            self._render_world_preferences()
            self._continue_close_after_ai_save()
        else:
            self._close_after_ai_save = None

    @Slot(str)
    def on_ai_settings_rebuild_requested(self, object_type: str) -> None:
        """Handle rebuild request from dialog."""
        self.rebuild_search_index(object_type)

    @Slot(str, str, int)
    def perform_semantic_search(
        self, query: str, object_type_filter: str, top_k: int
    ) -> None:
        """Perform semantic search and display results.

        Args:
            query: Search query text.
            object_type_filter: Filter by 'entity' or 'event', or empty for all.
            top_k: Number of results to return.

        """
        if self._search_thread is not None and self._search_thread.isRunning():
            self.window.ai_search_panel.set_status("A search is already running.")
            return
        db_path = getattr(self.window, "db_path", "")
        if not db_path:
            self.window.ai_search_panel.set_status(
                "Search failed: no active world database is available"
            )
            return

        self._last_search = (query, object_type_filter, top_k)
        self._search_scope = self._scope
        self._search_db_path = db_path
        self._search_obsolete = False
        self.window.ai_search_panel.set_searching(True)
        thread = QThread(self)
        criteria = {"scope": self._scope} if self._scope.tags else {}
        worker = SemanticSearchWorker(
            db_path,
            query,
            object_type_filter or None,
            top_k,
            **criteria,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_search_completed)
        worker.failed.connect(self._on_search_failed)
        worker.completed.connect(thread.quit)
        worker.failed.connect(thread.quit)
        # No deleteLater for the worker: Python owns it, and also releasing it in
        # _on_search_thread_finished would destroy it twice and abort.
        thread.finished.connect(self._on_search_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._search_thread = thread
        self._search_worker = worker
        thread.start()

    @Slot(list)
    def _on_search_completed(self, results: list[dict[str, object]]) -> None:
        """Display results returned by the background semantic worker."""
        if not self._search_is_current():
            return
        self.window.ai_search_panel.set_results(results)
        self.window.ai_search_panel.set_searching(False)

    @Slot(str)
    def _on_search_failed(self, message: str) -> None:
        """Restore search controls and display a background-worker error."""
        if not self._search_is_current():
            return
        self.window.ai_search_panel.set_status(f"Search failed: {message}")
        self.window.ai_search_panel.set_searching(False)

    @Slot()
    def _on_search_thread_finished(self) -> None:
        """Release references after a semantic-search thread exits."""
        self._search_worker = None
        self._search_thread = None
        if self._repeat_search and self._last_search is not None:
            self._repeat_search = False
            self.perform_semantic_search(*self._last_search)

    def _search_is_current(self) -> bool:
        return (
            not self._search_obsolete
            and self._search_scope == self._scope
            and self._search_db_path == getattr(self.window, "db_path", "")
        )

    def set_authoring_scope(self, scope: AuthoringScope) -> None:
        """Invalidate previous results and rerun the user's last search."""
        if scope == self._scope:
            return
        self._scope = scope
        if self._last_search is None:
            return
        self.window.ai_search_panel.set_results([])
        if self._search_thread is not None:
            self._search_obsolete = True
            self._repeat_search = True
            return
        self.perform_semantic_search(*self._last_search)

    def shutdown(self) -> None:
        """Stop an active semantic-search thread during application shutdown."""
        self._repeat_search = False
        thread = self._search_thread
        if thread is None or not thread.isRunning():
            return
        thread.requestInterruption()
        thread.quit()
        if not thread.wait(AI_SEARCH_THREAD_SHUTDOWN_MS):
            logger.warning("Semantic search did not stop in time; terminating thread")
            thread.terminate()
            thread.wait()

    @Slot(str)
    def rebuild_search_index(
        self, object_type: str, request: dict[str, Any] | None = None
    ) -> bool:
        """Dispatch index rebuild to the worker thread.

        Args:
            object_type: Type to rebuild ('all', 'entity', 'event').

        """
        try:
            worker = getattr(self.window, "worker", None)
            if (
                worker is None
                or not self.window.db_path
                or not worker.thread().isRunning()
            ):
                raise RuntimeError("Worker not ready for rebuild.")

            self.window.ai_search_panel.set_status(f"Rebuilding {object_type} index...")

            # Disable the rebuild button in the dialog while running
            dlg = self._settings_form()
            if dlg is not None:
                dlg.set_rebuild_in_progress(True)

            request = request or {}
            excluded = list(
                request.get("excluded_attributes", self.index_excluded_attributes)
            )
            identity = {
                key: request[key]
                for key in ("request_id", "database")
                if key in request
            }

            # Dispatch to worker thread via WorkerManager signal
            self.window.worker_manager.rebuild_index_requested.emit(
                object_type, excluded, identity
            )
            return True

        except Exception as e:
            logger.error(f"Failed to dispatch index rebuild: {e}")
            self.window.ai_search_panel.set_status(f"Rebuild failed: {e}")
            if (form := self._settings_form()) is not None:
                form.set_rebuild_in_progress(bool(self._index_jobs))
            return False

    @Slot(int, int, int)
    def on_index_rebuild_progress(self, done: int, total: int, pct: int) -> None:
        """Handle progress updates from the worker thread.

        Args:
            done: Items processed so far.
            total: Total items.
            pct: Percentage complete.

        """
        dlg = self._settings_form()
        if dlg is not None:
            dlg.update_rebuild_progress(done, total, pct)

    @Slot(int, int, int)
    def on_index_rebuild_finished(
        self,
        indexed: int,
        unchanged: int,
        failed: int,
    ) -> None:
        """Handle rebuild completion from the worker thread.

        Args:
            indexed: Number of newly indexed or updated items.
            unchanged: Number of items whose existing index was current.
            failed: Number of failed items.

        """
        if failed:
            msg = (
                f"Index rebuilt: {indexed} indexed, "
                f"{unchanged} unchanged, {failed} failed"
            )
        else:
            msg = f"Index rebuilt: {indexed} indexed, {unchanged} unchanged"
        self.window.ai_search_panel.set_status(msg)

        dlg = self._settings_form()
        if dlg is not None:
            dlg.set_rebuild_in_progress(bool(self._index_jobs))

        self.refresh_search_index_status()

    @Slot(dict)
    def on_index_job_state(self, snapshot: dict[str, object]) -> None:
        """Track session-scoped jobs so old cancellation cannot clear a new job."""
        session, identifier = snapshot.get("session"), snapshot.get("job_id")
        if "database" in snapshot and snapshot["database"] != str(self.window.db_path):
            return
        if not isinstance(session, str) or not isinstance(identifier, str):
            if snapshot.get("state") == "failed" and not self._index_jobs:
                self.window.ai_search_panel.set_status("Could not start index rebuild.")
                if (form := self._settings_form()) is not None:
                    form.set_rebuild_in_progress(False)
            return
        key = (session, identifier)
        if snapshot.get("state") in {"queued", "running"}:
            self._index_jobs.add(key)
        elif key in self._index_jobs:
            self._index_jobs.remove(key)
            if snapshot.get("state") == "cancelled" and not self._index_jobs:
                self.window.ai_search_panel.set_status("Index rebuild cancelled.")
        else:
            return
        dlg = self._settings_form()
        if dlg is not None:
            dlg.set_rebuild_in_progress(bool(self._index_jobs))

    @Slot(str, str)
    def on_search_result_selected(self, object_type: str, object_id: str) -> None:
        """Handle selection of a search result.

        Args:
            object_type: 'entity' or 'event'.
            object_id: Object UUID.

        """
        self.window.navigation_coordinator.set_global_selection(
            object_type, object_id, source_panel="ai_search"
        )

    @Slot()
    def refresh_search_index_status(self) -> None:
        """Refresh the search index status display."""
        self.window.worker_manager.load_embedding_stats_requested.emit()

    @Slot(dict)
    def on_embedding_stats_loaded(self, stats: dict[str, object]) -> None:
        """Update the settings dialog with worker-loaded index statistics."""
        try:
            from src.services.search_service import get_llm_settings_from_qsettings

            qsettings = get_llm_settings_from_qsettings()
            provider = qsettings["provider"]
            model = qsettings.get("st_model") or qsettings.get("lm_model") or "default"
            count_value = stats.get("count", 0)
            count = (
                int(count_value) if isinstance(count_value, (int, float, str)) else 0
            )
            last_time = stats.get("last_updated")
            last_indexed = (
                datetime.datetime.fromtimestamp(float(last_time)).strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
                if isinstance(last_time, (int, float))
                else "Never"
            )
            dialog = self._settings_form()
            if dialog is not None and dialog.isVisible():
                dialog.update_status(
                    model=f"{provider}:{model}",
                    counts=str(count),
                    last_updated=last_indexed,
                )
        except Exception:
            logger.exception("Failed to refresh index status")

    def _set_status(self, msg: str, duration: int = 5000) -> None:
        """Update the status bar and AI search panel with the same message."""
        self.window.status_bar.showMessage(msg, duration)
        self.window.ai_search_panel.set_status(msg)

"""Session ownership for opt-in MCP, independent of the application facade."""

from __future__ import annotations

import json
import secrets
import time
from collections import deque
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot

from src.core.generation_experiment_names import EXPERIMENT_TOOLS
from src.core.mcp_access import (
    MEDIA_TOOLS,
    SHARING_SCOPES,
    McpFailure,
    failure,
    without_map_details,
)
from src.services.generation_experiments import GenerationExperiments
from src.services.mcp_call_log import log_outcome
from src.services.mcp_compact import record_ids
from src.services.mcp_inbox import ApprovedParent
from src.services.mcp_read_task import DatabaseProvider, McpReadTask
from src.services.mcp_session import McpSession

if TYPE_CHECKING:
    from src.integrations.mcp.server import LocalMcpServer

_AUTHORING_TOOLS = (
    *MEDIA_TOOLS,
    "validate_changeset",
    "get_authoring_baseline",
    "submit_changeset",
    "get_changeset_status",
)


def _log_review(answer: dict[str, Any]) -> None:
    """Record applied proposals and refused review actions, not routine views."""
    action = str(answer.get("native", ""))
    data = answer.get("data")
    if isinstance(data, dict) and data.get("outcome") == "conflicted":
        answer = {**answer, "status": "CONFLICT", "reason_code": "CONFLICTED"}
    if action == "apply" or answer.get("status") != "OK":
        log_outcome(f"review_{action or 'apply'}", answer)


class McpCoordinator(QObject):
    """Own enable/stop and stale-result protection through narrow dependencies."""

    changed = Signal(dict)
    requested = Signal(dict)
    authoring = Signal(dict)
    review_result = Signal(dict)
    proposal_added = Signal()
    select_images = Signal(dict)
    _admitted = Signal(dict)
    _started = Signal(dict)
    _prepare = Signal(dict)
    _reset = Signal()

    def __init__(
        self,
        context: Callable[[], dict[str, str]],
        database: DatabaseProvider,
        db_thread: QThread,
        parent: QObject | None = None,
        *,
        local_model: Callable[[], str] | None = None,
        view_context: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        """Bind one feature endpoint on the existing DB thread."""
        super().__init__(parent)
        self._context = context
        self._db_thread = db_thread
        self._session: McpSession | None = None
        self._server: LocalMcpServer | None = None
        self._retiring: list[LocalMcpServer] = []
        self._state = "Off"
        self._message = ""
        self._activity: deque[dict[str, Any]] = deque(maxlen=200)
        self._requests: dict[str, tuple[str, float, int]] = {}
        self._lore_epoch = 0
        self._experiments = GenerationExperiments(self)
        self._experiments.changed.connect(self._emit)
        self._experiments.prepared.connect(self._verify_experiment)
        self._experiment_verifications: dict[str, str] = {}
        self._experiment_preparations: dict[str, tuple[str, dict[str, Any]]] = {}
        self._scopes: tuple[str, ...] = ()
        self._mode = "read"
        self._groups: tuple[str, ...] = ()
        self._image_folder: ApprovedParent | None = None
        self._local_model = local_model or (
            lambda: "sentence-transformers/all-MiniLM-L6-v2"
        )
        self._semantic_state = "unprepared"
        self._preparation_id = ""
        self._view_context = view_context or (lambda: {})
        self._view_version = 0
        self._semantic_refresh = QTimer(self)
        self._semantic_refresh.setSingleShot(True)
        self._semantic_refresh.setInterval(300)
        self._semantic_refresh.timeout.connect(self.prepare_semantic)
        from uuid import uuid4

        from src.commands.mcp_authoring import AuthoringTask
        from src.services.mcp_authority import Authority

        self.native_generation = str(uuid4())
        self.native_authority = Authority()
        self.pending_writes: dict[str, dict[str, Any]] = {}
        self.creation_tags: Callable[[], list[str]] = lambda: []
        self.submit_command: Callable[[Any, list[str]], bool] = lambda cmd, keys: False

        def authority(generation: str) -> Any:
            if generation == self.native_generation:
                return self.native_authority
            session = self._session
            return (
                session.authority
                if session and session.generation == generation
                else None
            )

        self.review_result.connect(_log_review)
        self.author_task = AuthoringTask(database, authority)
        self.author_task.selection.connect(
            self._selection, Qt.ConnectionType.QueuedConnection
        )
        self.author_task.moveToThread(db_thread)
        self.author_task.ready.connect(self._ready, Qt.ConnectionType.QueuedConnection)
        self.author_task.reviewed.connect(
            self._reviewed, Qt.ConnectionType.QueuedConnection
        )
        db_thread.finished.connect(self.author_task.deleteLater)
        self.authoring.connect(self.author_task.run, Qt.ConnectionType.QueuedConnection)
        self.author_task.finished.connect(
            self._completed, Qt.ConnectionType.QueuedConnection
        )
        self._task = McpReadTask(database, self._expired)
        self._task.moveToThread(db_thread)
        db_thread.finished.connect(self._task.deleteLater)
        self.requested.connect(self._task.run, Qt.ConnectionType.QueuedConnection)
        self._task.finished.connect(self._completed, Qt.ConnectionType.QueuedConnection)
        self._prepare.connect(
            self._task.preparation.prepare, Qt.ConnectionType.QueuedConnection
        )
        self._reset.connect(self._task.reset, Qt.ConnectionType.QueuedConnection)
        self._task.semantic_changed.connect(
            self._semantic_changed, Qt.ConnectionType.QueuedConnection
        )
        self._admitted.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)
        self._started.connect(self._on_started, Qt.ConnectionType.QueuedConnection)
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._check)

    @Slot(dict)
    def _selection(self, payload: dict[str, Any]) -> None:
        r = payload["request"]
        if self._session and self._session.generation == r["generation"]:
            auth = self._session.authority
            try:
                auth.check(r["sid"], r["epoch"], "propose", {"media"})
            except McpFailure:
                return
            self.select_images.emit(
                dict(
                    client=r["client"][:12],
                    queue=auth.media,
                    import_id=payload["import_id"],
                    purpose=r["arguments"].get("purpose", "gallery_image"),
                )
            )

    def review(self, action: dict[str, Any]) -> None:
        """Queue a human decision even if external sharing has stopped."""
        self.authoring.emit(
            {
                **action,
                **self._context(),
                "generation": self.native_generation,
                "deadline": time.monotonic() + 10,
            }
        )

    @Slot(dict)
    def _reviewed(self, response: dict[str, Any]) -> None:
        r = response["request"]
        if self._current(r):
            self.review_result.emit(
                {
                    **response["result"],
                    "native": r["native"],
                    "target": (r.get("client"), r.get("key"), r.get("revision")),
                }
            )

    def _current(self, r: dict[str, Any]) -> bool:
        context = self._context()
        if any(context.get(k) != r[k] for k in ("world_id", "database")):
            return False
        if r.get("native"):
            return r["generation"] == self.native_generation
        return bool(
            self._session
            and self._session.generation == r["generation"]
            and not self._session.expired(r["request_id"])
        )

    @Slot(dict)
    def _ready(self, payload: dict[str, Any]) -> None:
        from src.commands.mcp_changes import McpChangesCommand

        r = payload["request"]
        if not self._current(r):
            return
        command = McpChangesCommand(payload["title"])
        command.restore_base_state(payload["base"])
        self.pending_writes[command.command_id] = r
        if not self.submit_command(command, payload["touched"]):
            self.pending_writes.pop(command.command_id, None)
            self._answer(
                r, failure("CONFLICT", "RESOLVE_LOCAL_DRAFT_OR_PENDING_COMMAND")
            )

    def command_finished(self, result: Any) -> None:
        """Only report committed after the worker publishes its receipt."""
        r = self.pending_writes.pop(result.data.get("command_id", ""), None)
        if r and self._current(r):
            receipt = result.data.get("receipt")
            if result.success and receipt:
                self._activity.append(
                    {
                        "tool": "submit_changeset",
                        "client": r["client"][:12],
                        "outcome": "committed",
                        "count": receipt["count"],
                        "attachment_count": len(receipt.get("attachments", [])),
                        "record_ids": [
                            a["owner_id"] for a in receipt.get("attachments", [])
                        ],
                        "time": time.time(),
                    }
                )
                self._emit()
            if receipt and "maps" not in self._scopes:
                receipt = without_map_details(receipt)
            self._answer(
                r,
                {"status": "OK", "data": receipt, "world_id": r["world_id"]}
                if result.success and receipt
                else failure("CONFLICT", "REVALIDATE_CHANGESET"),
            )

    def _answer(self, r: dict[str, Any], answer: dict[str, Any]) -> None:
        if r.get("native"):
            self.review_result.emit({**answer, "native": r["native"]})
        elif self._session:
            self._requests.pop(r["request_id"], None)
            self._session.complete(dict(request_id=r["request_id"], result=answer))

    def _expired(self, identifier: str) -> bool:
        session = self._session
        if identifier in self._experiment_verifications:
            return session is None or not session.active
        if session is not None and identifier == self._preparation_id:
            return not session.active or self._semantic_state != "preparing"
        return session is None or session.expired(identifier)

    def snapshot(self) -> dict[str, Any]:
        """Return native presentation state without connection secrets."""
        world = self._context()
        return {
            "state": self._state,
            "message": self._message,
            "world_name": world.get("world_name", "No world loaded"),
            "world_id": world.get("world_id", ""),
            "activation": self._session.generation if self._session else "",
            "available": bool(world.get("database")) and self._db_thread.isRunning(),
            "activity": list(self._activity),
            "connections": self._session.connections.snapshot(
                self._session.authority.describe
            )
            if self._session
            else [],
            "scopes": list(self._scopes),
            "semantic_state": self._semantic_state,
        }

    def set_access(
        self,
        scopes: Iterable[str],
        mode: str = "read",
        groups: Iterable[str] = (),
    ) -> None:
        """Apply the policy to current and future assistants without a restart."""
        chosen = set(scopes)
        selected = tuple(key for key in SHARING_SCOPES if key in chosen)
        removed = set(self._scopes).difference(selected)
        added = set(selected).difference(self._scopes)
        self._scopes, self._mode, self._groups = selected, mode, tuple(groups)
        # Applying a map proposal in Kraken still needs these permissions.
        self.native_authority.set_policy(mode, self._groups)
        self.native_authority.set_scopes(selected)
        session = self._session
        if session is None:
            return
        session.authority.set_policy(mode, self._groups)
        session.authority.set_scopes(selected)
        session.scopes = selected
        if removed:
            self._withdraw_reads(session)
        if "semantic" in removed:
            self._semantic_refresh.stop()
            self._semantic_state = "unprepared"
            self._preparation_id = ""
            self._reset.emit()
        if "semantic" in added and self._state == "Active":
            self.prepare_semantic()
        self._emit()

    def _withdraw_reads(self, session: McpSession) -> None:
        """Release queued reads without content once their access has narrowed."""
        self._experiments.reset()
        self._experiment_preparations.clear()
        self._experiment_verifications.clear()
        for identifier, (tool, _, _) in list(self._requests.items()):
            # Authoring has its own recheck, and a saved change must be reported.
            if tool not in _AUTHORING_TOOLS:
                del self._requests[identifier]
                session.complete(
                    dict(request_id=identifier, result=failure("SCOPE_DISABLED"))
                )

    def set_image_folder(self, folder: ApprovedParent | None) -> None:
        """Use one approved folder for every assistant's shared-folder transfers."""
        self._image_folder = folder
        if self._session:
            self._session.authority.media.set_parent(folder)

    @Slot()
    def enable(self) -> None:
        """Start sharing the open world under the current access policy."""
        if self._state != "Off":
            return
        world = self._context()
        if not world.get("database") or not self._db_thread.isRunning():
            self._message = "Open a world and wait for its database to become ready."
            self._emit()
            return
        try:
            from src.integrations.mcp.discovery import SessionDiscovery
            from src.integrations.mcp.server import LocalMcpServer

            self._poll.start()
            self._message = ""
            self._state = "Starting"
            self._session = McpSession(
                world, self._admitted.emit, self._scopes, self._mode, self._groups
            )
            self._session.authority.media.set_parent(self._image_folder)
            generation = self._session.generation
            self._server = LocalMcpServer(
                self._session,
                SessionDiscovery(),
                lambda result: self._started.emit({**result, "generation": generation}),
            )
            self._server.start()
        except Exception:
            if self._session is not None:
                self._session.revoke()
                self._session = None
            self._state = "Off"
            self._message = "AI access could not be loaded. Kraken keeps trying."
            self._poll.stop()
            self._emit()
            return
        self._emit()

    @Slot()
    def stop(self, reason: str = "SESSION_ENDED") -> None:
        """Revoke before asynchronous socket shutdown; never wait on the GUI."""
        from uuid import uuid4

        self.native_generation = str(uuid4())
        self._semantic_refresh.stop()
        self._experiments.reset()
        self._experiment_preparations.clear()
        self._experiment_verifications.clear()
        if self._session is not None:
            self._session.revoke(reason)
        self._poll.start()
        self._state = "Stopping"
        if self._server is not None:
            self._server.stop()
            self._retiring.append(self._server)
            self._server = None
        self._session = None
        self._semantic_state = "unprepared"
        self._preparation_id = ""
        self._reset.emit()
        self._requests.clear()
        self._emit()
        self._check()

    @Slot()
    def stop_sharing(self) -> None:
        """Identify the deliberate local Stop action separately from lifecycle exit."""
        self.stop("SHARING_DISABLED")

    def view_changed(self, *_args: Any) -> None:
        """Version GUI observations without treating cursor movement as a DB edit."""
        self._view_version += 1

    def _capture_view(self) -> dict[str, Any]:
        """Capture live scalar coordinates and the observation clock on the GUI."""
        now = datetime.now(timezone.utc)
        local = now.astimezone()
        offset = local.utcoffset()
        return {
            **self._view_context(),
            "view_version": self._view_version,
            "observed_at_utc": now.isoformat(),
            "system_time": {
                "utc": now.isoformat(),
                "utc_offset_seconds": offset.total_seconds()
                if offset is not None
                else None,
                "timezone_label": local.tzname(),
            },
        }

    @Slot()
    def prepare_semantic(self) -> None:
        """Honor local semantic opt-in with cancellable installed-model preparation."""
        session = self._session
        if (
            session is None
            or not session.active
            or self._state != "Active"
            or "semantic" not in self._scopes
            or self._semantic_state == "preparing"
        ):
            return
        if self._context() != session.world:
            self._stop_changed_world()
            return
        self._semantic_refresh.stop()
        self._semantic_state = "preparing"
        self._preparation_id = "prepare:" + secrets.token_urlsafe(24)
        self._prepare.emit(
            {
                **session.world,
                "generation": session.generation,
                "request_id": self._preparation_id,
                "model": self._local_model(),
            }
        )
        self._emit()

    @Slot(dict)
    def _semantic_changed(self, result: dict[str, Any]) -> None:
        if self._session is None or result["generation"] != self._session.generation:
            return
        if "request_id" in result and result["request_id"] != self._preparation_id:
            return
        self._semantic_state = result["state"]
        if self._semantic_state == "stale":
            self._semantic_refresh.start()
        self._emit()

    @Slot(dict)
    def _on_started(self, result: dict[str, Any]) -> None:
        if self._session is None or result["generation"] != self._session.generation:
            return
        if "error" in result:
            self._message = (
                "AI access could not start. Another Kraken window may be using it. "
                "Turn AI access off there. Kraken keeps trying."
            )
            self.stop()
        else:
            starting = self._state == "Starting"
            self._state = "Active"
            if starting and "semantic" in self._scopes:
                self.prepare_semantic()
            else:
                self._emit()

    @Slot(dict)
    def _dispatch(self, request: dict[str, Any]) -> None:
        session = self._session
        if session is None or session.generation != request["generation"]:
            return
        if self._context() != session.world:
            self._stop_changed_world()
            return
        if not session.expired(request["request_id"]):
            # The request may have waited here while the user narrowed access.
            request["scopes"] = list(self._scopes)
            if request["tool"] in EXPERIMENT_TOOLS:
                if self._dispatch_experiment(request):
                    return
            if request["tool"] == "get_time_context":
                try:
                    request["view_context"] = self._capture_view()
                except Exception:
                    session.complete(
                        {
                            "request_id": request["request_id"],
                            "result": failure("INTERNAL_ERROR"),
                        }
                    )
                    return
            self._requests[request["request_id"]] = (
                request["tool"],
                time.monotonic(),
                self._lore_epoch,
            )
            request["semantic_state"] = self._semantic_state
            if request["tool"] in _AUTHORING_TOOLS:
                request["creation_tags"] = self.creation_tags()
                request.setdefault("deadline", time.monotonic() + 10)
                self.authoring.emit(request)
            else:
                self.requested.emit(request)

    @Slot(dict)
    def _completed(self, response: dict[str, Any]) -> None:
        session = self._session
        identifier = self._experiment_verifications.pop(response["request_id"], None)
        if identifier is not None:
            if session is not None:
                self._experiments.publish(
                    identifier, response["result"].get("revision", "")
                )
            return
        request = self._requests.pop(response["request_id"], None)
        if session is None or request is None:
            return
        if self._context() != session.world:
            self._stop_changed_world()
            return
        result = response["result"]
        preparation = self._experiment_preparations.pop(response["request_id"], None)
        if preparation is not None:
            identifier, arguments = preparation
            try:
                if session.expired(response["request_id"]):
                    raise McpFailure("TIMEOUT")
                if request[2] != self._lore_epoch:
                    raise McpFailure("WORLD_CHANGED")
                if "revision" not in result:
                    raise McpFailure(result.get("status", "INTERNAL_ERROR"))
                self._experiments.prepare(
                    identifier,
                    result,
                    arguments,
                    session.world["database"],
                    session.world["world_id"],
                    maps="maps" in self._scopes,
                )
                result = self._experiment_result(
                    {
                        "experiment_id": identifier,
                        "state": "preparing",
                    }
                )
            except McpFailure as exc:
                self._experiments.entries[identifier]["state"] = "failed"
                result = exc.as_result()
            except Exception:
                self._experiments.entries[identifier]["state"] = "failed"
                result = failure("INTERNAL_ERROR")
            response["result"] = result
        if request[2] != self._lore_epoch:
            result = failure("WORLD_CHANGED")
            response["result"] = result
        if session.expired(response["request_id"]):
            result = failure("TIMEOUT")
            response["result"] = result
        self._withhold_maps(request[0], result)
        self._activity.append(
            {
                "tool": request[0],
                "outcome": result["status"],
                "elapsed_ms": round((time.monotonic() - request[1]) * 1000),
                "bytes": len(json.dumps(result).encode()),
                "record_ids": self._record_ids(result.get("data")),
                "time": time.time(),
            }
        )
        session.complete(response)
        if (
            request[0] == "submit_changeset"
            and (result.get("data") or {}).get("outcome") == "proposed"
        ):
            self.proposal_added.emit()
        self._emit()

    def _withhold_maps(self, tool: str, result: dict[str, Any]) -> None:
        """Recheck Maps access, which may have narrowed since the worker answered."""
        data = result.get("data")
        if (
            tool in _AUTHORING_TOOLS
            and "maps" not in self._scopes
            and isinstance(data, dict)
        ):
            result["data"] = without_map_details(data)

    def invalidate(self, *_args: Any) -> None:
        """Reject queued results whose saved lore changed before delivery."""
        self._lore_epoch += 1
        for entry in self._experiments.entries.values():
            if entry["state"] == "preparing":
                entry["state"] = "failed"
                entry["error"] = "WORLD_CHANGED"
        if self._semantic_state in {"ready", "preparing", "stale"}:
            self._semantic_state = "stale"
            self._preparation_id = ""
            self._reset.emit()
            self._semantic_refresh.start()
            self._emit()

    def _verify_experiment(self, identifier: str) -> None:
        """Queue final revision verification without extending a protocol request."""
        if self._session is None:
            return
        request_id = "experiment:" + secrets.token_urlsafe(18)
        self._experiment_verifications[request_id] = identifier
        self.requested.emit(
            {
                **self._session.world,
                "generation": self._session.generation,
                "request_id": request_id,
                "tool": "prepare_generation_experiment",
                "arguments": {"_verify": True},
            }
        )

    def _experiment_result(self, data: dict[str, Any]) -> dict[str, Any]:
        """Wrap detached job data with current session identity."""
        assert self._session is not None
        return {
            "schema_version": 1,
            "status": "OK",
            "data": data,
            "world_id": self._session.world["world_id"],
            "session_generation": self._session.generation,
        }

    def _dispatch_experiment(self, request: dict[str, Any]) -> bool:
        """Admit local jobs separately from revision-sensitive factual reads."""
        assert self._session is not None
        try:
            if "generation" not in self._scopes:
                raise McpFailure("SCOPE_DISABLED")
            args = request["arguments"]
            if args.get("active_map_id") and "maps" not in self._scopes:
                raise McpFailure("SCOPE_DISABLED")
            if (
                args.get("expected_world_id", request["world_id"])
                != request["world_id"]
            ):
                raise McpFailure("WORLD_CHANGED")
            if (
                args.get("expected_session_generation", request["generation"])
                != request["generation"]
            ):
                raise McpFailure("UNAVAILABLE", "SESSION_ENDED")
            if request["tool"] == "prepare_generation_experiment":
                identifier, fresh = self._experiments.reserve(args)
                if fresh:
                    self._experiment_preparations[request["request_id"]] = (
                        identifier,
                        args,
                    )
                    return False
                data = {"experiment_id": identifier}
            else:
                data = self._experiments.call(request["tool"], args)
            result = self._experiment_result(data)
        except McpFailure as exc:
            result = exc.as_result()
        except (KeyError, TypeError, ValueError):
            result = failure("INVALID_INPUT")
        self._session.complete({"request_id": request["request_id"], "result": result})
        return True

    @staticmethod
    def _record_ids(value: Any) -> list[str]:
        """Log factual identities, excluding authored values and missing records."""
        return record_ids(value)

    def _check(self) -> None:
        if self._session is not None and self._context() != self._session.world:
            self._stop_changed_world()
            return
        if self._session:
            self._session.authority.media.purge(expired_only=True)
            # Disconnect is handled on the HTTP thread, outside ordinary tool calls.
            if self._session.disconnected.is_set():
                self._session.disconnected.clear()
                self._emit()
        self._retiring = [thread for thread in self._retiring if thread.is_alive()]
        if self._state == "Stopping" and not self._retiring:
            self._state = "Off"
            self._poll.stop()
            self._emit()

    def _emit(self) -> None:
        self.changed.emit(self.snapshot())

    def _stop_changed_world(self) -> None:
        """Report only the trusted context change, never replacement-world facts."""
        world = self._context()
        if not world.get("world_id"):
            reason = "NO_WORLD_SELECTED"
        elif not world.get("database"):
            reason = "WORLD_NOT_READY"
        else:
            reason = "WORLD_CHANGED"
        self.stop(reason)

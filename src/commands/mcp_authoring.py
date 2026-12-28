"""Worker-side preparation for connector and native review requests."""

import json
import threading
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from src.commands.mcp_changes import McpChangesCommand
from src.commands.mcp_planning import Prepared, prepare, require
from src.core.mcp_access import (
    MAX_RESULT_BYTES,
    MEDIA_TOOLS,
    OPERATION_GROUPS,
    McpFailure,
    failure,
)
from src.services import mcp_gallery
from src.services.db_service import DatabaseService
from src.services.mcp_authority import Authority
from src.services.mcp_baselines import baseline, digest, gallery_revision
from src.services.mcp_contracts import check_preconditions
from src.services.mcp_facts import saved_tags
from src.services.mcp_read_service import McpReadService
from src.services.mcp_read_task import DatabaseProvider
from src.services.mcp_upload_command import upload_command
from src.services.repositories.mcp_changes import Changes

_PREVIEW_LIMIT = 20
_PROPOSAL_LIMIT = 20


def _permissions(r: dict[str, Any], auth: Authority) -> dict[str, Any]:
    """Describe only the caller's requested operations, even when disallowed."""
    args = r["arguments"]
    data = args.get("changeset")
    ops = data.get("operations") if isinstance(data, dict) else None
    required = {"media"} if r["tool"] in MEDIA_TOOLS else set()
    if isinstance(ops, list):
        required.update(
            OPERATION_GROUPS[name]
            for op in ops
            if isinstance(op, dict)
            and isinstance(name := op.get("operation"), str)
            and name in OPERATION_GROUPS
        )
    access = auth.describe(r["client"], r["sid"])
    return dict(
        required_groups=sorted(required),
        missing_groups=sorted(required.difference(access["groups"])),
        required_mode="direct" if args.get("mode") == "commit" else "reviewed",
    )


class AuthoringTask(QObject):
    """Run on the existing database thread with detached request data."""

    selection = Signal(dict)
    finished = Signal(dict)
    ready = Signal(dict)
    reviewed = Signal(dict)

    def __init__(
        self, database: DatabaseProvider, authority: Callable[[str], Authority | None]
    ) -> None:
        """Bind worker-owned storage and thread-safe generation lookup."""
        super().__init__()
        self.database = database
        self.drafts = DraftGuard()
        self.unique_world: Callable[[str], bool] = lambda world: True
        self.authority = authority
        self.previews: dict[str, tuple[dict[str, str], float]] = {}

    @Slot(dict)
    def run(self, r: dict[str, Any]) -> None:
        """Keep validation errors free of private paths and saved prose."""
        try:
            result = {
                "status": "OK",
                "world_id": r["world_id"],
                "data": self.dispatch(r),
            }
            if result["data"].get("_queued"):
                return
            if (
                not r.get("native")
                and len(json.dumps(result).encode()) > MAX_RESULT_BYTES
            ):
                raise McpFailure("RESULT_TOO_LARGE")
        except McpFailure as exc:
            result = exc.as_result()
            if exc.code == "PERMISSION_DENIED" and not r.get("native"):
                auth = self.authority(r["generation"])
                if auth:
                    result.update(_permissions(r, auth))
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            result = failure("INVALID_ARGUMENT", "CHECK_CHANGESET")
        except Exception:
            result = failure("INTERNAL_ERROR")
        if r.get("native"):
            self.reviewed.emit(dict(request=r, result=result))
        else:
            self.finished.emit(dict(request_id=r["request_id"], result=result))

    def dispatch(self, r: dict[str, Any]) -> dict[str, Any]:
        """Resolve the current activation before touching the world."""
        db = self.database()
        auth = self.authority(r["generation"])
        if not db or str(db.db_path) != r["database"]:
            raise McpFailure("WORLD_CHANGED")
        if r.get("native") == "apply" or r.get("tool") == "submit_changeset":
            if not self.unique_world(r["world_id"]):
                raise McpFailure("CONFLICT", "AMBIGUOUS_WORLD")
        if r.get("native"):
            return self._review(db, r)
        if not auth:
            raise McpFailure("WORLD_CHANGED")
        args = r["arguments"]
        world = r["world_id"]
        check_preconditions(args, r, McpReadService.revision(db))
        if r["tool"] == "get_authoring_baseline":
            saved = baseline(db, world, args["kind"], args["id"])
            if (
                args["kind"] in ("entity", "event")
                and "media" in auth.describe(r["client"], r["sid"])["groups"]
            ):
                saved["gallery_revision"] = gallery_revision(
                    db, world, args["kind"], args["id"]
                )
            return saved
        if r["tool"] in MEDIA_TOOLS:
            return self._media(r, db, auth)
        mode = args.get("mode", "propose")
        require(mode in ("commit", "propose"))
        auth.check(r["sid"], r["epoch"], mode, set(), start=r["tool"])
        store = Changes(db.require_connection(), world)
        if r["tool"] == "get_changeset_status":
            require(args["world_id"] == world)
            found = store.latest(r["client"], args["idempotency_key"])
            if not found:
                raise McpFailure("NOT_FOUND")
            return _public(found)
        return self._submit(db, r, auth, store, mode)

    def _media(
        self, r: dict[str, Any], db: DatabaseService, auth: Authority
    ) -> dict[str, Any]:
        args = r["arguments"]
        who = (r["client"], r["sid"], r["epoch"])
        auth.check(r["sid"], r["epoch"], "propose", {"media"})
        pending_bytes = 0
        if r["tool"] in (
            "request_image_selection",
            "prepare_image_import",
            "prepare_upload",
        ):
            pending_bytes = mcp_gallery.pending_bytes(
                db.require_connection(), r["client"]
            )
        if r["tool"] in ("prepare_image_transfer", "verify_image_transfer") or (
            r["tool"] == "prepare_image_import" and "transfer_id" in args
        ):
            from src.services.mcp_media import MAX_BYTES

            size = args.get("byte_count")
            if r["tool"] == "prepare_image_import":
                require(type(size) is int and 0 < size <= MAX_BYTES, "IMAGE_LIMIT")
            item, reserved = auth.media.inbox.exchange(
                who[0], who[1], r["tool"], args, size or 0
            )
            try:
                with auth.lock:
                    if time.monotonic() >= r["deadline"]:
                        raise McpFailure("TIMEOUT")
                    auth.check(r["sid"], r["epoch"], "propose", {"media"})
                    return auth.media.admit_transfer(
                        who, r["tool"], item, reserved, pending_bytes
                    )
            except McpFailure:
                if reserved:
                    reserved.discard()
                elif r["tool"] == "prepare_image_transfer":
                    item.challenge.discard(retire=True)
                raise
        with auth.lock:
            auth.check(r["sid"], r["epoch"], "propose", {"media"})
            if r["tool"] == "prepare_upload":
                key, upload = auth.media.reserve_upload(
                    who,
                    args["byte_count"],
                    args["sha256"],
                    pending_bytes,
                    args["purpose"],
                )
                return dict(
                    import_id=key,
                    **upload_command(auth.media.port, key, upload.token, upload.size),
                )
            result = auth.media.request(who, r["tool"], args, pending_bytes)
        if r["tool"] == "request_image_selection":
            self.selection.emit(dict(request=r, import_id=result["import_id"]))
        return result

    def _submit(
        self,
        db: DatabaseService,
        r: dict[str, Any],
        auth: Authority,
        store: Changes,
        mode: str,
    ) -> dict[str, Any]:
        data = r["arguments"]["changeset"]
        key = data["idempotency_key"]
        client = r["client"]
        signature = digest([mode, data])
        validate = r["tool"] == "validate_changeset"
        previous = store.latest(client, key)
        if previous and not validate:
            if signature != previous["signature"]:
                raise McpFailure("CONFLICT", "IDEMPOTENCY_KEY_REUSED")
            auth.check(r["sid"], r["epoch"], mode, set(previous["groups"]))
            return _public(previous)
        if "inherit_scope" in data:
            data = dict(data)
            inherit = data.pop("inherit_scope")
            require(type(inherit) is bool)
            if inherit:
                data["operations"] = [
                    {"tags": list(r["creation_tags"]), **op}
                    if op.get("operation") in ("create_entity", "create_event")
                    else op
                    for op in data["operations"]
                ]
        cache_key = digest(
            [
                r["generation"],
                r["sid"],
                {k: v for k, v in data.items() if k != "confirmation"},
            ]
        )
        ids, stamp = self.previews.get(cache_key, (None, time.time()))
        if any(
            isinstance(op, dict) and op.get("operation") == "attach_image"
            for op in data.get("operations", [])
        ):
            auth.check(r["sid"], r["epoch"], mode, {"media"})
        plan = prepare(db, store.world, data, ids, stamp)

        def check() -> None:
            if time.monotonic() >= r["deadline"]:
                raise McpFailure("TIMEOUT")
            auth.check(r["sid"], r["epoch"], mode, plan.groups)

        check()
        tokens = {
            op["staged_image_id"]
            for op in data["operations"]
            if op["operation"] == "attach_image"
        }
        who = (r["client"], r["sid"], r["epoch"])
        images = auth.media.resolve(who, tokens) if tokens else {}
        if validate:
            self.previews[cache_key] = (plan.ids, stamp)
            if len(self.previews) > _PREVIEW_LIMIT:
                self.previews.pop(next(iter(self.previews)))
            return dict(
                outcome="validated",
                required_groups=sorted(plan.groups),
                timing=plan.timing.review() if plan.timing else None,
            )
        row = dict(
            client=client,
            key=key,
            signature=signature,
            changeset=data,
            groups=sorted(plan.groups),
            revision=0,
            stamp=stamp,
            ids=plan.ids,
            fingerprint=data.get("confirmation"),
        )
        if images:
            row["media"] = {key: image.metadata() for key, image in images.items()}
        if mode == "commit":
            if images:
                row["_images"] = images
                row["_consume"] = lambda: auth.media.consume(tokens)

                def media_check() -> None:
                    check()
                    auth.media.resolve(who, tokens)

                return self._queue(db, r, row, plan, media_check)
            return self._queue(db, r, row, plan, check)
        with db.transaction():
            require(len(store.pending(client)) < _PROPOSAL_LIMIT, "PROPOSAL_LIMIT")
            row.update(
                revision=1,
                outcome="proposed",
                observed=_values(db, data),
                timing=plan.timing.review() if plan.timing else None,
            )
            mcp_gallery.reserve(db.require_connection(), client, images)
            store.append(row)
            check()
            if tokens:
                auth.media.resolve(who, tokens)
        auth.media.consume(tokens)
        return _public(row)

    def _queue(
        self,
        db: DatabaseService,
        r: dict[str, Any],
        row: dict[str, Any],
        plan: Prepared,
        check: Callable[[], None],
    ) -> dict[str, Any]:
        if (
            plan.timing
            and plan.timing.needs_review
            and row.get("fingerprint") != plan.timing.fingerprint
        ):
            raise McpFailure("CONFLICT", "CONFIRM_TIMING")
        cmd = McpChangesCommand(
            "MCP " + row["client"][:12] + " · " + row["changeset"]["title"]
        )
        checked_at = self.drafts.version()
        touched = set(plan.touched)
        if plan.timing:
            touched.update(plan.timing.updated)
        for op in row["changeset"]["operations"]:
            if op["operation"] == "create_relation":
                touched.update(
                    op[side]["id"] for side in ("source", "target") if "id" in op[side]
                )
            elif op["operation"] == "update_relation":
                rel = db.get_relation(op["id"]) or {}
                touched.update([rel["source_id"], rel["target_id"]])

        def admit() -> None:
            self.drafts.check(checked_at, touched)
            check()

        cmd.issue(db, row, admit, r["deadline"])
        self.ready.emit(
            dict(
                request=r,
                base=cmd.base_state_dict(),
                title=cmd.title,
                touched=list(touched),
            )
        )
        return {"_queued": True}

    def _review(self, db: DatabaseService, r: dict[str, Any]) -> dict[str, Any]:
        store = Changes(db.require_connection(), r["world_id"])
        action = r["native"]
        if action == "list":
            return _review_rows(db, store)
        row = store.latest(r["client"], r["key"])
        if (
            not row
            or row["revision"] != r["revision"]
            or row["outcome"] not in ("proposed", "conflicted")
        ):
            raise McpFailure("CONFLICT", "STALE_PROPOSAL")

        def check() -> None:
            if not self.authority(r["generation"]):
                raise McpFailure("WORLD_CHANGED")

        check()
        if action == "preview":
            previews = {}
            for key, meta in row.get("media", {}).items():
                image = mcp_gallery.load(
                    db.require_connection(), key, row["client"], "pending"
                )
                if image.metadata()["digest"] != meta["digest"]:
                    raise McpFailure("CONFLICT", "MEDIA_CHANGED")
                previews[key] = image.preview
            return dict(previews=previews)
        old = set(row.get("media", {}))
        if action == "reject":
            row.update(outcome="rejected")
        else:
            if action == "revise":
                row["changeset"]["operations"] = r["operations"]
            try:
                plan = prepare(
                    db,
                    store.world,
                    row["changeset"],
                    None if action == "revise" else row["ids"],
                    row["stamp"],
                )
            except McpFailure as exc:
                if action != "apply" or str(exc) != "CONFLICT":
                    raise
                row.update(outcome="conflicted")
            else:
                if action == "apply":
                    row["fingerprint"] = (row.get("timing") or {}).get("fingerprint")
                    return self._queue(db, r, row, plan, check)
                row.update(
                    outcome="proposed",
                    ids=plan.ids,
                    timing=plan.timing.review() if plan.timing else None,
                )
        with db.transaction():
            keep = (
                {
                    op["staged_image_id"]
                    for op in row["changeset"]["operations"]
                    if op["operation"] == "attach_image"
                }
                if action != "reject"
                else set()
            )
            require(keep <= old)
            if old:
                mcp_gallery.release(db.require_connection(), old - keep, row["client"])
                row["media"] = {k: row["media"][k] for k in keep}
            row["revision"] += 1
            store.append(row)
            check()
        return _public(row)


class DraftGuard:
    """Detect newly dirty editors between worker preparation and admission."""

    def __init__(self) -> None:
        """Track the most recent draft change per record."""
        self.lock = threading.Lock()
        self.epoch = 0
        self.changes: dict[str, int] = {}

    def changed(self, key: str) -> None:
        """Record a GUI notification without exposing any Qt objects."""
        with self.lock:
            self.epoch += 1
            self.changes[key] = self.epoch

    def version(self) -> int:
        """Capture a baseline before asking the GUI for dispatch."""
        with self.lock:
            return self.epoch

    def check(self, version: int, keys: set[str]) -> None:
        """Abort overlapping work even if an autosave is already queued."""
        with self.lock:
            if any(self.changes.get(k, 0) > version for k in keys):
                raise McpFailure("CONFLICT", "LOCAL_DRAFT")


def _values(db: DatabaseService, data: dict[str, Any]) -> dict[str, Any]:
    values = {}
    for op in data["operations"]:
        if "id" not in op:
            continue
        key = op["id"]
        if op["operation"] == "update_relation":
            rel = db.get_relation(key) or {}
            state = {**(rel.get("attributes") or {}), "rel_type": rel.get("rel_type")}
        else:
            obj = (
                db.get_entity(key)
                if op["operation"] == "update_entity"
                else db.get_event(key)
            )
            state = obj.to_dict() if obj else {}
            if obj:
                state["tags"] = [t["name"] for t in saved_tags(db, obj)]
        values[key] = {
            field: state.get(field)
            for field in op
            if field not in ("expected_revision", "operation", "id")
        }
    return values


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return row.get("receipt") or dict(
        outcome=row["outcome"], revision=row["revision"], idempotency_key=row["key"]
    )


def _review_rows(db: DatabaseService, store: Changes) -> dict[str, Any]:
    rows = store.pending()
    for item in rows:
        item["current"] = _values(db, item["changeset"])
        for op in item["changeset"]["operations"]:
            if op["operation"] == "attach_image":
                ref = op["owner"]
                name = ref.get("temp_id", "")
                if "id" in ref:
                    owner = (
                        db.get_entity(ref["id"])
                        if ref["kind"] == "entity"
                        else db.get_event(ref["id"])
                    )
                    name = owner.name if owner else "(missing)"
                else:
                    name = next(
                        (
                            x.get("name", name)
                            for x in item["changeset"]["operations"]
                            if x.get("temp_id") == name
                        ),
                        name,
                    )
                item["media"][op["staged_image_id"]]["owner_name"] = name
    return {"rows": rows}

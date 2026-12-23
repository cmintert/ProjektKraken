"""Translate a bounded authoring request into canonical commands without writing."""

import math
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from src.commands.attach_media import AttachMediaCommand
from src.commands.base_command import BaseCommand
from src.commands.composite_command import CompositeCommand
from src.commands.entity_commands import CreateEntityCommand, UpdateEntityCommand
from src.commands.event_commands import CreateEventCommand, UpdateEventCommand
from src.commands.event_timing_intents import request_for_command, timing_intent
from src.commands.relation_commands import AddRelationCommand, UpdateRelationCommand
from src.core.markdown_content import extract_wikilinks
from src.core.mcp_access import (
    MAX_DEPENDENCIES,
    MAX_OPERATIONS,
    MAX_REQUEST_KEY,
    MAX_TEMP_ID,
    McpFailure,
)
from src.services.authored_relation_service import AuthoredRelationService
from src.services.db_service import DatabaseService
from src.services.event_timing.planning import TimingChangePlan, prepare_change
from src.services.event_timing.store import capture
from src.services.mcp_baselines import baseline, gallery_revision
from src.services.mcp_facts import saved_tags
from src.services.mcp_media import MAX_BATCH

CAPTION_LIMIT = 2048
_FIELDS = {"name", "type", "description", "tags"}
_TIMING = {"lore_date", "lore_duration"}
_REL = {"rel_type", "notes", "citation"}
_REF = {"kind", "id", "expected_revision"}


def require(valid: object, reason: str = "INVALID_OPERATION") -> None:
    """Report only fixed public reasons."""
    if not valid:
        raise McpFailure("INVALID_ARGUMENT", reason)


@contextmanager
def _at(path: str) -> Iterator[None]:
    """Report only trusted schema names and original array positions."""
    try:
        yield
    except McpFailure as exc:
        field = exc.field or {
            "STALE_OBJECT": "expected_revision",
            "STALE_GALLERY": "expected_revision",
            "DUPLICATE_TEMP_ID": "temp_id",
            "TEMP_ID_LIMIT": "temp_id",
            "WIKILINK_CHANGE": "description",
            "IMAGE_LIMIT": "staged_image_id",
            "DUPLICATE_TARGET": "id",
        }.get(exc.reason_code or "")
        exc.field = f"{path}.{field}" if field else path
        raise


def _text(value: Any) -> str:
    require(isinstance(value, str) and value.strip())
    return value.strip()


def _targets(text: str) -> set[str]:
    return {link.target for link in extract_wikilinks(text)}


@dataclass
class Prepared:
    """Worker-local plan. Only detached payloads cross the queue."""

    root: CompositeCommand
    ids: dict[str, str]
    groups: set[str]
    touched: dict[str, str]
    timing: TimingChangePlan | None


def _record(
    db: DatabaseService, kind: str, key: str, create: bool, fields: dict[str, Any]
) -> BaseCommand:
    event = kind == "event"
    require(fields and set(fields) <= (_FIELDS | _TIMING if event else _FIELDS))
    current = None if create else (db.get_event(key) if event else db.get_entity(key))
    for name in ("name", "type"):
        if name in fields or (create and (name == "name" or not event)):
            with _at(name):
                fields[name] = _text(fields.get(name))
    if "description" in fields:
        description = fields["description"]
        require(
            isinstance(description, str)
            and _targets(description)
            == _targets(current.description if current else ""),
            "WIKILINK_CHANGE",
        )
    attrs = dict(current.attributes) if current else {}
    if "tags" in fields:
        tags = fields.pop("tags")
        require(isinstance(tags, list))
        attrs["_tags"] = list({_text(t).casefold(): _text(t) for t in tags}.values())
    elif current:
        attrs["_tags"] = [t["name"] for t in saved_tags(db, current)]
    if attrs:
        fields["attributes"] = attrs
    if event:
        _timing(db, key, create, fields)
        if create:
            return CreateEventCommand(dict(fields, id=key), select_after_create=False)
        return UpdateEventCommand(key, fields)
    if create:
        return CreateEntityCommand(dict(fields, id=key), select_after_create=False)
    return UpdateEntityCommand(key, fields)


def _timing(
    db: DatabaseService, key: str, create: bool, fields: dict[str, Any]
) -> None:
    if create:
        with _at("lore_date"):
            require("lore_date" in fields)
    elif not _TIMING.intersection(fields):
        fields["__preserve_timing"] = True
        return
    else:
        event = db.get_event(key)
        require(
            event
            and event.lore_date is not None
            and not event.is_recurring
            and not event.temporal_expression
            and _fixed(event),
            "ADVANCED_TIMING",
        )
    for field in _TIMING.intersection(fields):
        value = fields[field]
        with _at(field):
            require(
                type(value) in (float, int)
                and math.isfinite(value)
                and (field != "lore_duration" or value >= 0),
                "INVALID_TIMING",
            )


def _fixed(event: Any) -> bool:
    from src.core.event_timing.definitions import EventTimingDefinition

    timing = EventTimingDefinition.from_event(event)
    return timing.start.instant is not None and timing.end_mode != "independent"


def _saved(db: DatabaseService, world: str, ref: dict[str, Any]) -> str:
    require(isinstance(ref, dict) and set(ref) == _REF)
    key = _text(ref["id"])
    if (
        baseline(db, world, ref["kind"], key)["expected_revision"]
        != ref["expected_revision"]
    ):
        raise McpFailure("CONFLICT", "STALE_OBJECT")
    return key


def _endpoint(
    db: DatabaseService,
    world: str,
    ref: dict[str, Any],
    created: dict[str, tuple[str, str]],
) -> str:
    require(isinstance(ref, dict) and ref.get("kind") in ("entity", "event"))
    if "temp_id" not in ref:
        return _saved(db, world, ref)
    require(set(ref) == {"kind", "temp_id"})
    kind, key = created.get(_text(ref["temp_id"]), ("", ""))
    require(kind == ref["kind"], "INVALID_REFERENCE")
    return key


def _relation(
    db: DatabaseService,
    world: str,
    key: str,
    create: bool,
    fields: dict[str, Any],
    created: dict[str, tuple[str, str]],
) -> BaseCommand:
    row = {} if create else db.get_relation(key) or {}
    require(fields and set(fields) <= (_REL | {"source", "target"} if create else _REL))
    with _at("rel_type"):
        rel_type = _text(fields.get("rel_type", row.get("rel_type")))
    for name in (rel_type, row.get("rel_type", "")):
        AuthoredRelationService.require_authored_type(name)
    attrs = dict(row.get("attributes") or {})
    for name in ("notes", "citation"):
        if name in fields:
            value = fields[name]
            require(value is None or isinstance(value, str))
            if value is None:
                attrs.pop(name, None)
            else:
                attrs[name] = value
    if create:
        with _at("source"):
            source = _endpoint(db, world, fields.get("source", {}), created)
        with _at("target"):
            target = _endpoint(db, world, fields.get("target", {}), created)
        command = AddRelationCommand(source, target, rel_type, attrs)
        command._created_rel_ids = [key]
        return command
    return UpdateRelationCommand(key, row["target_id"], rel_type, attrs, expected=row)


def _operations(data: dict[str, Any], world: str) -> list[dict[str, Any]]:
    require(
        set(data)
        <= {
            "version",
            "world_id",
            "title",
            "operations",
            "dependencies",
            "idempotency_key",
            "confirmation",
        }
    )
    require(type(data.get("version")) is int and data["version"] == 1)
    _bounded(data)
    if data.get("world_id") != world:
        raise McpFailure("WORLD_CHANGED")
    _text(data.get("title"))
    require(len(_text(data.get("idempotency_key"))) <= MAX_REQUEST_KEY, "KEY_LIMIT")
    ops = data.get("operations")
    deps = data.get("dependencies", [])
    require(
        isinstance(ops, list)
        and 0 < len(ops) <= MAX_OPERATIONS
        and all(isinstance(op, dict) for op in ops),
        "OPERATION_LIMIT",
    )
    require(
        isinstance(deps, list) and len(deps) <= MAX_DEPENDENCIES, "DEPENDENCY_LIMIT"
    )
    return data["operations"]


def _bounded(value: Any, depth: int = 0) -> None:
    maximum_depth = 6
    require(depth <= maximum_depth, "CHANGESET_DEPTH")
    if isinstance(value, dict):
        for item in value.values():
            _bounded(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _bounded(item, depth + 1)


def _attachments(
    db: DatabaseService,
    world: str,
    ops: list[dict[str, Any]],
    created: dict[str, tuple[str, str]],
    touched: dict[str, str],
) -> list[AttachMediaCommand]:
    result = []
    tokens: set[str] = set()
    for index, op in enumerate(ops):
        with _at(f"operations[{index}]"):
            if op.get("operation") != "attach_image":
                continue
            require(
                set(op)
                <= {
                    "operation",
                    "owner",
                    "expected_revision",
                    "staged_image_id",
                    "caption",
                }
            )
            with _at("staged_image_id"):
                token = _text(op.get("staged_image_id"))
            require(
                token == op["staged_image_id"]
                and token not in tokens
                and len(tokens) < MAX_BATCH,
                "IMAGE_LIMIT",
            )
            tokens.add(token)
            ref = op.get("owner", {})
            require(isinstance(ref, dict) and ref.get("kind") in ("entity", "event"))
            kind = ref["kind"]
            if "temp_id" in ref:
                require("expected_revision" not in op)
                key = _endpoint(db, world, ref, created)
            else:
                require(set(ref) == {"kind", "id"})
                key = _text(ref["id"])
                if gallery_revision(db, world, kind, key) != op.get(
                    "expected_revision"
                ):
                    raise McpFailure("CONFLICT", "STALE_GALLERY")
                touched[key] = kind
            caption = op.get("caption")
            require(
                caption is None
                or isinstance(caption, str)
                and len(caption) <= CAPTION_LIMIT
            )
            result.append(AttachMediaCommand(kind, key, token, caption))
    return result


def prepare(
    db: DatabaseService,
    world: str,
    data: dict[str, Any],
    ids: dict[str, str] | None = None,
    stamp: float | None = None,
) -> Prepared:
    """Resolve saved and temporary identities before planning the entire batch."""
    ops = _operations(data, world)
    for index, dep in enumerate(data.get("dependencies", [])):
        with _at(f"dependencies[{index}]"):
            _saved(db, world, dep)
    created: dict[str, tuple[str, str]] = {}
    touched: dict[str, str] = {}
    groups: set[str] = set()
    commands: list[BaseCommand] = []
    for index, op in sorted(
        enumerate(ops), key=lambda x: str(x[1].get("operation")).endswith("_relation")
    ):
        with _at(f"operations[{index}]"):
            if op.get("operation") == "attach_image":
                ref = op.get("owner")
                if isinstance(ref, dict) and "temp_id" in ref:
                    require(_text(ref["temp_id"]) in created, "INVALID_REFERENCE")
                continue
            fields = dict(op)
            verb, _, kind = _text(fields.pop("operation", None)).partition("_")
            require(
                verb in ("create", "update") and kind in ("entity", "event", "relation")
            )
            create = verb == "create"
            groups.add("create" if create else "modify")
            if create:
                with _at("temp_id"):
                    temp = _text(fields.pop("temp_id", None))
                require(len(temp) <= MAX_TEMP_ID, "TEMP_ID_LIMIT")
                require(temp not in created, "DUPLICATE_TEMP_ID")
                key = ids[temp] if ids is not None else str(uuid.uuid4())
                created[temp] = (kind, key)
            else:
                key = _saved(
                    db,
                    world,
                    dict(
                        kind=kind,
                        id=fields.pop("id", None),
                        expected_revision=fields.pop("expected_revision", None),
                    ),
                )
            require(key not in touched, "DUPLICATE_TARGET")
            touched[key] = kind
            commands.append(
                _relation(db, world, key, create, fields, created)
                if kind == "relation"
                else _record(db, kind, key, create, fields)
            )
    attachments = _attachments(db, world, ops, created, touched)
    if attachments:
        groups.add("media")
        commands.extend(attachments)
    if stamp is not None:
        for child in commands:
            if isinstance(child, CreateEventCommand):
                child.event.created_at = child.event.modified_at = stamp
    root = CompositeCommand(commands, data["title"])
    plan = None
    if timing_intent(root):
        snapshot = capture(db)
        plan = prepare_change(snapshot, request_for_command(root, snapshot))
        require(not plan.errors, "TIMING_CONFLICT")
    return Prepared(
        root, {t: k for t, (_, k) in created.items()}, groups, touched, plan
    )

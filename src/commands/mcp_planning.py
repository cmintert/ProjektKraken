"""Translate a bounded authoring request into canonical commands without writing."""

import math
import uuid
from dataclasses import dataclass, field
from typing import Any

from src.commands.attach_media import AttachMediaCommand
from src.commands.base_command import BaseCommand
from src.commands.composite_command import CompositeCommand
from src.commands.entity_commands import CreateEntityCommand, UpdateEntityCommand
from src.commands.event_commands import CreateEventCommand, UpdateEventCommand
from src.commands.event_timing_intents import request_for_command, timing_intent
from src.commands.mcp_plan_checks import at, check_references, fresh, require, text
from src.commands.mcp_spatial_planning import SpatialPlan, SpatialPlanner
from src.commands.relation_commands import AddRelationCommand, UpdateRelationCommand
from src.core.markdown_content import extract_wikilinks
from src.core.mcp_access import (
    MAP_OPERATIONS,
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
from src.services.mcp_baselines import gallery_revision
from src.services.mcp_facts import saved_tags
from src.services.mcp_media import MAX_BATCH

CAPTION_LIMIT = 2048
_MAX_DEPTH = 6
# A region nests parts, holes, rings and vertices below its operation.
_OPERATION_DEPTH = 2
_MAX_GEOMETRY_DEPTH = 9
_FIELDS = {"name", "type", "description", "tags"}
_TIMING = {"lore_date", "lore_duration"}
_REL = {"rel_type", "notes", "citation"}
_REF = {"kind", "id", "expected_revision"}


def _targets(prose: str) -> set[str]:
    return {link.target for link in extract_wikilinks(prose)}


@dataclass
class Prepared:
    """Worker-local plan. Only detached payloads cross the queue."""

    root: CompositeCommand
    ids: dict[str, str]
    groups: set[str]
    touched: dict[str, str]
    timing: TimingChangePlan | None
    spatial: SpatialPlan = field(default_factory=SpatialPlan)


def _record(
    db: DatabaseService, kind: str, key: str, create: bool, fields: dict[str, Any]
) -> BaseCommand:
    event = kind == "event"
    require(fields and set(fields) <= (_FIELDS | _TIMING if event else _FIELDS))
    current = None if create else (db.get_event(key) if event else db.get_entity(key))
    for name in ("name", "type"):
        if name in fields or (create and (name == "name" or not event)):
            with at(name):
                fields[name] = text(fields.get(name))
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
        attrs["_tags"] = list({text(t).casefold(): text(t) for t in tags}.values())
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
        with at("lore_date"):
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
    for name in _TIMING.intersection(fields):
        value = fields[name]
        with at(name):
            require(
                type(value) in (float, int)
                and math.isfinite(value)
                and (name != "lore_duration" or value >= 0),
                "INVALID_TIMING",
            )


def _fixed(event: Any) -> bool:
    from src.core.event_timing.definitions import EventTimingDefinition

    timing = EventTimingDefinition.from_event(event)
    return timing.start.instant is not None and timing.end_mode != "independent"


def _saved(db: DatabaseService, world: str, ref: dict[str, Any]) -> str:
    require(isinstance(ref, dict) and set(ref) == _REF)
    return fresh(db, world, ref["kind"], ref["id"], ref["expected_revision"])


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
    kind, key = created.get(text(ref["temp_id"]), ("", ""))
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
    with at("rel_type"):
        rel_type = text(fields.get("rel_type", row.get("rel_type")))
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
        with at("source"):
            source = _endpoint(db, world, fields.get("source", {}), created)
        with at("target"):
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
    text(data.get("title"))
    require(len(text(data.get("idempotency_key"))) <= MAX_REQUEST_KEY, "KEY_LIMIT")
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


def _bounded(value: Any, depth: int = 0, maximum: int = _MAX_DEPTH) -> None:
    require(depth <= maximum, "CHANGESET_DEPTH")
    if isinstance(value, dict):
        for key, item in value.items():
            shape = key == "geometry" and depth == _OPERATION_DEPTH
            _bounded(item, depth + 1, _MAX_GEOMETRY_DEPTH if shape else maximum)
    elif isinstance(value, list):
        for item in value:
            _bounded(item, depth + 1, maximum)


def _attachments(
    db: DatabaseService,
    world: str,
    ops: list[dict[str, Any]],
    created: dict[str, tuple[str, str]],
    touched: dict[str, str],
) -> list[AttachMediaCommand]:
    result = []
    tokens: set[str] = set()
    # A background keeps its exact bytes; a gallery image is converted.
    backgrounds = {
        op.get("staged_image_id") for op in ops if op.get("operation") == "create_map"
    }
    for index, op in enumerate(ops):
        with at(f"operations[{index}]"):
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
            with at("staged_image_id"):
                token = text(op.get("staged_image_id"))
            require(
                token == op["staged_image_id"]
                and token not in tokens
                and len(tokens) < MAX_BATCH,
                "IMAGE_LIMIT",
            )
            require(token not in backgrounds, "IMAGE_PURPOSE")
            tokens.add(token)
            ref = op.get("owner", {})
            require(isinstance(ref, dict) and ref.get("kind") in ("entity", "event"))
            kind = ref["kind"]
            if "temp_id" in ref:
                require("expected_revision" not in op)
                key = _endpoint(db, world, ref, created)
            else:
                require(set(ref) == {"kind", "id"})
                key = text(ref["id"])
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
    media: dict[str, dict[str, Any]] | None = None,
) -> Prepared:
    """Resolve saved and temporary identities before planning the entire batch."""
    ops = _operations(data, world)
    check_references(db, world, data)
    for index, dep in enumerate(data.get("dependencies", [])):
        with at(f"dependencies[{index}]"):
            _saved(db, world, dep)
    created: dict[str, tuple[str, str]] = {}
    touched: dict[str, str] = {}
    groups: set[str] = set()
    commands: list[BaseCommand] = []
    names: dict[str, str] = {}
    for index, op in sorted(
        enumerate(ops), key=lambda x: str(x[1].get("operation")).endswith("_relation")
    ):
        with at(f"operations[{index}]"):
            if op.get("operation") in MAP_OPERATIONS:
                continue
            if op.get("operation") == "attach_image":
                ref = op.get("owner")
                if isinstance(ref, dict) and "temp_id" in ref:
                    require(text(ref["temp_id"]) in created, "INVALID_REFERENCE")
                continue
            fields = dict(op)
            verb, _, kind = text(fields.pop("operation", None)).partition("_")
            require(
                verb in ("create", "update") and kind in ("entity", "event", "relation")
            )
            create = verb == "create"
            groups.add("create" if create else "modify")
            if create:
                with at("temp_id"):
                    temp = text(fields.pop("temp_id", None))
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
            if isinstance(fields.get("name"), str):
                names[key] = fields["name"].strip()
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
    spatial = SpatialPlanner(
        db,
        world,
        ops,
        created=created,
        names=names,
        timing=plan,
        ids=ids,
        stamp=stamp,
        media=media,
    ).run()
    return Prepared(
        root,
        {t: k for t, (_, k) in created.items()},
        groups | spatial.groups,
        touched,
        plan,
        spatial,
    )

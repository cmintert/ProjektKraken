"""Publish the v1 contract while preserving the original payload for hashing."""

from typing import Annotated, Any

from pydantic import WithJsonSchema

from src.core.mcp_access import (
    MAX_DEPENDENCIES,
    MAX_OPERATIONS,
    MAX_REQUEST_KEY,
    MAX_TEMP_ID,
    OPERATION_GROUPS,
    SPATIAL_KINDS,
    failure,
)

Schema = dict[str, Any]
_STRING = {"type": "string"}
_TEXT = {"type": "string", "minLength": 1}
_REVISION = {
    **_TEXT,
    "description": "Use the expected_revision from the original read.",
}
_KIND = {"enum": ["entity", "event"]}


def _object(fields: Schema, *required: str) -> Schema:
    return dict(
        type="object",
        properties=fields,
        required=list(required),
        additionalProperties=False,
    )


_TEMP = _object(dict(kind=_KIND, temp_id=_TEXT), "kind", "temp_id")
_SAVED = _object(
    dict(kind=_KIND, id=_TEXT, expected_revision=_REVISION),
    "kind",
    "id",
    "expected_revision",
)
_ENDPOINT = {"oneOf": [_TEMP, _SAVED]}


_TEMP_ID = {**_TEXT, "maxLength": MAX_TEMP_ID}
_EARLIER = {
    **_object(dict(temp_id=_TEXT), "temp_id"),
    "description": "The temp_id of an earlier operation.",
}
_UNIT = {"type": "number", "minimum": 0, "maximum": 1}
_POINT = _object(dict(x=_UNIT, y=_UNIT), "x", "y")
_RING = {"type": "array", "items": _POINT}
_PART = _object(
    dict(outer=_RING, holes={"type": "array", "items": _RING}), "outer", "holes"
)
_GEOMETRY = {
    "description": (
        "The complete shape. A path or simple region is one list of points. "
        "Use outer with holes, or polygons for separate parts. Do not repeat "
        "the first point at the end."
    ),
    "oneOf": [
        _RING,
        _PART,
        _object(dict(polygons={"type": "array", "items": _PART}), "polygons"),
    ],
}


def _saved(revision: str, source: str) -> Schema:
    """Accept a saved record with its revision, or an earlier operation's one."""
    fields = {"id": _TEXT, revision: {**_TEXT, "description": f"From {source}."}}
    return {"oneOf": [_object(fields, "id", revision), _EARLIER]}


_MAP = _saved("expected_revision", "read_map or a map baseline")
_MAP_LAYERS = _saved(
    "expected_layers_revision", "read_map layers or a map_layers baseline"
)
_LAYER = {"oneOf": [_object(dict(id=_TEXT), "id"), _EARLIER]}
_TIMING = {
    "description": (
        "Either a lore date, or a link to the start or end of an Event. "
        "Kraken calculates a linked date and keeps it up to date."
    ),
    "oneOf": [
        _object(dict(lore_date={"type": "number"}), "lore_date"),
        _object(
            dict(
                event=_saved("expected_revision", "the Event"),
                endpoint={"enum": ["start", "end"]},
                offset_seconds={"type": "integer"},
            ),
            "event",
            "endpoint",
        ),
    ],
}
_LAYER_SETTINGS: Schema = dict(
    parent=_LAYER,
    index={"type": "integer", "minimum": 0},
    visible={"type": "boolean"},
    opacity=_UNIT,
    mutually_exclusive={"type": "boolean"},
    notes=_STRING,
)
_ICON = {**_TEXT, "description": "An id from list_marker_icons, for points only."}
_STATES_REVISION = {
    **_TEXT,
    "description": "expected_states_revision of the feature. Needed with timing.",
}
_UPDATE: Schema = dict(id=_TEXT, expected_revision=_REVISION)
# Fields, required fields, and whether an update needs one more field.
_MAP_FIELDS: dict[str, tuple[Schema, tuple[str, ...], bool]] = {
    "create_map": (
        dict(
            temp_id=_TEMP_ID,
            name=_TEXT,
            staged_image_id={
                **_TEXT,
                "description": "An image staged with purpose map_background.",
            },
            description=_STRING,
        ),
        ("temp_id", "name", "staged_image_id"),
        False,
    ),
    "create_map_layer": (
        dict(temp_id=_TEMP_ID, map=_MAP_LAYERS, name=_TEXT, **_LAYER_SETTINGS),
        ("temp_id", "map", "name"),
        False,
    ),
    "update_map_layer": (
        dict(id=_TEXT, map=_MAP_LAYERS, name=_TEXT, **_LAYER_SETTINGS),
        ("id", "map"),
        True,
    ),
    "create_map_feature": (
        dict(
            temp_id=_TEMP_ID,
            map=_MAP,
            object=_ENDPOINT,
            feature_type={"enum": ["point", "path", "region"]},
            position={**_POINT, "description": "For a point."},
            geometry=_GEOMETRY,
            label=_TEXT,
            icon_id=_ICON,
            layer=_LAYER,
        ),
        ("temp_id", "map", "object", "feature_type"),
        False,
    ),
    "update_map_feature": (
        dict(
            **_UPDATE,
            label=_TEXT,
            position=_POINT,
            geometry=_GEOMETRY,
            icon_id=_ICON,
        ),
        ("id", "expected_revision"),
        True,
    ),
    "create_map_state": (
        dict(
            temp_id=_TEMP_ID,
            feature=_saved("expected_states_revision", "read_map"),
            geometry=_GEOMETRY,
            timing=_TIMING,
        ),
        ("temp_id", "feature", "geometry", "timing"),
        False,
    ),
    "update_map_state": (
        dict(
            **_UPDATE,
            expected_states_revision=_STATES_REVISION,
            geometry=_GEOMETRY,
            timing=_TIMING,
        ),
        ("id", "expected_revision"),
        True,
    ),
    "remove_map_state": (_UPDATE, ("id", "expected_revision"), False),
}


def _map_operation(name: str) -> Schema:
    fields, required, changes = _MAP_FIELDS[name]
    result = _object({"operation": {"const": name}, **fields}, "operation", *required)
    if changes:
        result["minProperties"] = len(required) + 2
    return result


def _operation(name: str) -> Schema:
    if name in _MAP_FIELDS:
        return _map_operation(name)
    fields: Schema = {"operation": {"const": name}}
    required = ["operation"]
    if name == "attach_image":
        fields.update(
            staged_image_id=_TEXT,
            caption={"type": ["string", "null"], "maxLength": 2048},
            owner={"oneOf": [_TEMP, _object(dict(kind=_KIND, id=_TEXT), "kind", "id")]},
            expected_revision={
                **_TEXT,
                "description": "Use gallery_revision for a saved owner only.",
            },
        )
        result = _object(fields, "operation", "owner", "staged_image_id")
        result["if"] = {"properties": {"owner": {"required": ["id"]}}}
        result["then"] = {"required": ["expected_revision"]}
        result["else"] = {"not": {"required": ["expected_revision"]}}
        return result
    create = name.startswith("create_")
    if create:
        fields["temp_id"] = _TEMP_ID
        required.append("temp_id")
    else:
        fields.update(id=_TEXT, expected_revision=_REVISION)
        required.extend(("id", "expected_revision"))
    if name.endswith("_relation"):
        nullable = {"type": ["string", "null"]}
        fields.update(rel_type=_TEXT, notes=nullable, citation=nullable)
        if create:
            fields.update(source=_ENDPOINT, target=_ENDPOINT)
            required.extend(("source", "target", "rel_type"))
    else:
        fields.update(
            name=_TEXT,
            type=_TEXT,
            description=_STRING,
            tags={"type": "array", "items": _TEXT},
        )
        event = name.endswith("_event")
        if event:
            fields.update(
                lore_date={"type": "number"},
                lore_duration={"type": "number", "minimum": 0},
            )
        if create:
            required.extend(("name", "lore_date" if event else "type"))
    result = _object(fields, *required)
    if not create:
        result["minProperties"] = len(required) + 1
    return result


_OPERATIONS = {name: _operation(name) for name in OPERATION_GROUPS}


def _types(schema: Schema) -> set[str]:
    if "oneOf" in schema:
        return set().union(*(_types(option) for option in schema["oneOf"]))
    kind = schema.get("type", "string")
    return set(kind if isinstance(kind, list) else [kind])


def _outline(schema: Schema) -> Schema:
    """Keep a field's name and type and leave its inner shape out."""
    if "enum" in schema:
        return {"enum": schema["enum"]}
    kinds = sorted(_types(schema))
    result: Schema = {"type": kinds[0] if len(kinds) == 1 else kinds}
    if schema.get("items") == _TEXT:
        result["items"] = {"type": "string"}
    return result


def _summary(name: str) -> str:
    """Name one operation's required and optional fields."""
    schema = _OPERATIONS[name]
    required = [f for f in schema["required"] if f != "operation"]
    optional = [f for f in schema["properties"] if f not in schema["required"]]
    text = f"{name}: {','.join(required)}"
    return f"{text} [{','.join(optional)}]" if optional else text


def _outline_operation() -> Schema:
    fields: Schema = {
        "operation": {
            "enum": list(_OPERATIONS),
            "description": "Fields, then optional ones in brackets. "
            + "; ".join(_summary(name) for name in _OPERATIONS),
        }
    }
    for schema in _OPERATIONS.values():
        for field, detail in schema["properties"].items():
            fields.setdefault(field, _outline(detail))
    return _object(fields, "operation")


def operation_schemas(names: list[str]) -> dict[str, Any]:
    """Return the exact schema of each named operation."""
    unknown = [name for name in names if name not in _OPERATIONS]
    if unknown or not names:
        return failure("INVALID_ARGUMENT", "CHECK_CHANGESET")
    return {"status": "OK", "data": {name: _OPERATIONS[name] for name in names}}


def _changeset(operation: Schema) -> Schema:
    return _object(
        dict(
            version={"type": "integer", "const": 1},
            world_id=_TEXT,
            title=_TEXT,
            idempotency_key={**_TEXT, "maxLength": MAX_REQUEST_KEY},
            inherit_scope={"type": "boolean"},
            confirmation={
                **_TEXT,
                "description": (
                    "data.timing.fingerprint from validate_changeset of this same "
                    "changeset, needed when its needs_review is true. Not user approval."
                ),
            },
            dependencies={
                "type": "array",
                "maxItems": MAX_DEPENDENCIES,
                "items": _object(
                    dict(
                        kind={"enum": ["entity", "event", "relation", *SPATIAL_KINDS]},
                        id=_TEXT,
                        expected_revision=_REVISION,
                    ),
                    "kind",
                    "id",
                    "expected_revision",
                ),
            },
            operations={
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_OPERATIONS,
                "items": operation,
            },
        ),
        "version",
        "world_id",
        "title",
        "idempotency_key",
        "operations",
    )


_CHANGESET = _changeset({"oneOf": list(_OPERATIONS.values())})

# Some clients cut a tool schema over 5,000 bytes and drop the nested shapes,
# leaving empty operations. Advertise an outline that fits and let
# describe_operations return the exact shapes as an ordinary result.
# Leave final validation to the worker. Coercion or default insertion here
# could change the saved signature or turn an omitted value into an edit.
Changeset = Annotated[dict[str, Any], WithJsonSchema(_changeset(_outline_operation()))]

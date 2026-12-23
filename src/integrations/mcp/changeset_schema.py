"""Publish the v1 contract while preserving the original payload for hashing."""

from typing import Annotated, Any

from pydantic import WithJsonSchema

from src.core.mcp_access import (
    MAX_DEPENDENCIES,
    MAX_OPERATIONS,
    MAX_REQUEST_KEY,
    MAX_TEMP_ID,
    OPERATION_GROUPS,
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


def _operation(name: str) -> Schema:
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
        fields["temp_id"] = {**_TEXT, "maxLength": MAX_TEMP_ID}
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


_CHANGESET = _object(
    dict(
        version={"type": "integer", "const": 1},
        world_id=_TEXT,
        title=_TEXT,
        idempotency_key={**_TEXT, "maxLength": MAX_REQUEST_KEY},
        inherit_scope={"type": "boolean"},
        confirmation=_TEXT,
        dependencies={
            "type": "array",
            "maxItems": MAX_DEPENDENCIES,
            "items": _object(
                dict(
                    kind={"enum": ["entity", "event", "relation"]},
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
            "items": {"oneOf": [_operation(name) for name in OPERATION_GROUPS]},
        },
    ),
    "version",
    "world_id",
    "title",
    "idempotency_key",
    "operations",
)

# Leave final validation to the worker. Coercion or default insertion here
# could change the saved signature or turn an omitted value into an edit.
Changeset = Annotated[dict[str, Any], WithJsonSchema(_CHANGESET)]

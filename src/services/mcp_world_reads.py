"""Explicitly scoped read-only Longform, map and attachment projections."""

from collections.abc import Callable
from typing import Any

from src.core.mcp_access import McpFailure
from src.services.db_service import DatabaseService
from src.services.longform_builder import build_longform_sequence, validate_doc_id
from src.services.mcp_contracts import require_scope
from src.services.mcp_facts import object_key
from src.services.mcp_map_facts import (
    feature_page,
    feature_states,
    marker_icons,
    read_map_facts,
)
from src.services.mcp_map_geometry import read_geometry
from src.services.mcp_public import public_projection
from src.services.mcp_sections import Continuation, page_limit, section_page
from src.services.mcp_spatial_baselines import layers_revision


class McpWorldReads:
    """Read saved records without changing outline metadata or loading image bodies."""

    def __init__(self, resume: Continuation, remember: Continuation) -> None:
        """Borrow bounded session cursor operations from the read adapter."""
        self._resume, self._remember = resume, remember

    @staticmethod
    def supports(tool: str) -> bool:
        """Only these fixed tools can access broader world content."""
        return tool in {
            "read_longform",
            "browse_maps",
            "read_map",
            "read_map_geometry",
            "list_marker_icons",
            "list_attachments",
        }

    def execute(
        self,
        db: DatabaseService,
        request: dict[str, Any],
        revision: str,
        expired: Callable[[], bool],
    ) -> dict[str, Any]:
        """Require the applicable permission before reading any scoped records."""
        tool, args = request["tool"], request["arguments"]
        scope = {"read_longform": "longform", "list_attachments": "attachments"}.get(
            tool, "maps"
        )
        require_scope(request, scope)
        self._expired = expired
        if tool == "read_map_geometry":
            return read_geometry(db, args)
        limit = page_limit(args)
        offset = self._resume(args, request, revision) or 0
        if tool == "read_map" and args.get("section") in {
            "markers",
            "paths",
            "regions",
        }:
            source = {**args, "_world": request["world_id"]}
            data, continuation = feature_page(db, source, expired, offset, limit)
            data = public_projection(data)
        else:
            source = {**args, "_world": request["world_id"]}
            rows, facts = self._read(db, tool, source)
            data, continuation = section_page(public_projection(rows), offset, limit)
            data.update(facts)
        data.update(
            done=continuation is None,
            partial=continuation is not None,
            next_cursor=self._remember(continuation, args, request, revision)
            if continuation is not None
            else None,
            provenance={"kind": "saved", "section": tool},
        )
        return data

    def _read(
        self, db: DatabaseService, tool: str, args: dict[str, Any]
    ) -> tuple[Any, dict[str, Any]]:
        """Return the rows, and facts that describe all of them together."""
        if tool == "list_marker_icons":
            return marker_icons(db, args.get("category")), {}
        if tool != "read_map":
            return self._rows(db, tool, args), {}
        item = db.get_map(str(args.get("map_id", "")))
        if item is None:
            raise McpFailure("NOT_FOUND")
        if args.get("section") == "states":
            return feature_states(db, item, args)
        rows = read_map_facts(db, args, self._expired)
        if args.get("section") == "layers":
            revision = layers_revision(args["_world"], item)
            return rows, {"expected_layers_revision": revision}
        return rows, {}

    def _rows(self, db: DatabaseService, tool: str, args: dict[str, Any]) -> Any:
        if tool == "read_longform":
            return self._longform(db, args)
        if tool == "list_attachments":
            kind, identifier = object_key(args)
            owner = (
                db.get_entity(identifier)
                if kind == "entity"
                else db.get_event(identifier)
            )
            if owner is None:
                raise McpFailure("NOT_FOUND")
            return [
                {
                    "id": item.id,
                    "owner_kind": kind,
                    "owner_id": identifier,
                    "caption": item.caption,
                    "order_index": item.order_index,
                    "dimensions": item.resolution,
                    "image_available": True,
                }
                for item in db.get_attachment_repo().list_by_owner(kind, identifier)
            ]
        return [
            {"id": row["id"], "name": row["name"]}
            for row in db.require_connection().execute(
                "SELECT id, name FROM maps ORDER BY name COLLATE NOCASE, id"
            )
        ]

    @staticmethod
    def _longform(db: DatabaseService, args: dict[str, Any]) -> list[dict[str, Any]]:
        doc_id = args.get("doc_id", "default")
        try:
            validate_doc_id(doc_id)
            rows = build_longform_sequence(
                db.require_connection(), doc_id, include_content=False
            )
        except (ValueError, TypeError, RecursionError) as exc:
            raise McpFailure("INVALID_DOCUMENT") from exc
        return [
            {
                "id": row["id"],
                "kind": "entity" if row["table"] == "entities" else "event",
                "name": row["name"],
                "heading_level": row["heading_level"],
                "parent_id": row["meta"].get("parent_id"),
                "title_override": row["meta"].get("title_override"),
                "position": row["meta"].get("position"),
                "doc_id": doc_id,
            }
            for row in rows
        ]

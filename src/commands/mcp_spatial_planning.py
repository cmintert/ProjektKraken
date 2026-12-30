"""Plan assistant changes to maps from saved data, without writing anything.

Operations run in the order given. Each one sees the result of the earlier
ones, and may name only records that an earlier operation creates.
"""

from __future__ import annotations

import math
import re
import time
import uuid
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from PIL import Image

from src.commands.base_command import BaseCommand
from src.commands.feature_geometry_commands import ReplaceFeatureGeometryStatesCommand
from src.commands.layer_commands import UpdateLayerTreeCommand
from src.commands.map_crud_commands import CreateMapCommand
from src.commands.marker_commands import CreateMarkerCommand, UpdateMarkerCommand
from src.commands.mcp_plan_checks import at, fresh, require, stale, text
from src.core.event_binding import (
    EventBinding,
    describe_link,
    format_moment,
    lore_second,
)
from src.core.event_timing.exact import exact_event_date
from src.core.feature_geometry_state import (
    FeatureGeometryState,
    calculate_feature_anchor,
    resolve_feature_geometry,
    validate_coordinates,
    validate_feature_geometry,
)
from src.core.map import Map, MapLayerNode
from src.core.map_constants import MAP_LAYER_TYPE_BASEMAP, MAP_LAYER_TYPE_GROUP
from src.core.map_layer_tree import (
    default_group,
    feature_node,
    insert,
    locate,
    locate_feature,
    new_layer_tree,
    walk,
)
from src.core.marker import MapFeature
from src.core.marker_appearance import MARKER_ICON_ID_ATTRIBUTE
from src.core.mcp_access import (
    MAP_OPERATIONS,
    MAX_TEMP_ID,
    OPERATION_GROUPS,
    McpFailure,
)
from src.core.region_draft import resolve_region_draft
from src.core.region_geometry import Geometry
from src.core.region_multipart import RegionGeometry
from src.core.temporal_expression import MAX_LORE_DAY
from src.services.db_service import DatabaseService
from src.services.event_timing.planning import TimingChangePlan
from src.services.geometry_binding_service import resolve_bindings
from src.services.marker_icon_catalog import MarkerIconCatalog
from src.services.mcp_map_facts import icon_catalog
from src.services.mcp_spatial_baselines import find_state
from src.services.mcp_temporal import calendar_converter

Created = dict[str, tuple[str, str]]
_MAX_NAME = 200
_MAX_NOTES = 8000
_EXTENSIONS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
_LAYER_FIELDS = {
    "name",
    "parent",
    "index",
    "visible",
    "opacity",
    "mutually_exclusive",
    "notes",
}


@dataclass
class SpatialPlan:
    """Commands in execution order, and what they affect."""

    commands: list[BaseCommand] = field(default_factory=list)
    groups: set[str] = field(default_factory=set)
    # Saved resources whose new revisions belong in the receipt.
    changed: list[tuple[str, str]] = field(default_factory=list)
    map_ids: list[str] = field(default_factory=list)
    backgrounds: dict[str, CreateMapCommand] = field(default_factory=dict)
    # One creator-facing description of each operation, for native review.
    reviews: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _States:
    """The dated states of one feature while the batch is planned."""

    feature: MapFeature
    saved: list[dict[str, Any]]
    rows: dict[str, dict[str, Any]]
    # States placed at a time by this batch, with the operation that did it.
    placed: dict[str, int] = field(default_factory=dict)
    touched: set[str] = field(default_factory=set)


def _refused(reason: str, explanation: str) -> McpFailure:
    failure = McpFailure("INVALID_ARGUMENT", reason)
    failure.explanation = explanation
    return failure


def plan_geometry(feature_type: str, geometry: Any) -> tuple[Geometry, str]:
    """Return the shape Kraken will save, and a notice if parts were combined.

    Raises:
        McpFailure: If the shape is incomplete, invalid or outside the map.
    """
    try:
        if feature_type != "region":
            validate_feature_geometry(feature_type, geometry)
            return deepcopy(geometry), ""
        region = RegionGeometry.from_geometry(geometry)
        validate_coordinates(geometry)
        draft = resolve_region_draft(region.to_geometry())
        validate_feature_geometry(feature_type, draft.geometry)
        return draft.geometry, draft.merge_notice
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        known = isinstance(exc, ValueError)
        raise _refused(
            "INVALID_GEOMETRY", str(exc) if known else "Unrecognized geometry."
        ) from exc


def _position(value: Any) -> tuple[float, float]:
    require(isinstance(value, dict) and set(value) == {"x", "y"}, "INVALID_GEOMETRY")
    for number in value.values():
        require(
            type(number) in (int, float) and math.isfinite(number) and 0 <= number <= 1,
            "INVALID_GEOMETRY",
        )
    return float(value["x"]), float(value["y"])


def _name(value: Any) -> str:
    name = text(value)
    require(len(name) <= _MAX_NAME)
    return name


class SpatialPlanner:
    """Turn the map operations of one batch into existing reversible commands."""

    def __init__(
        self,
        db: DatabaseService,
        world: str,
        ops: list[dict[str, Any]],
        *,
        created: Created,
        names: dict[str, str],
        timing: TimingChangePlan | None = None,
        ids: dict[str, str] | None = None,
        stamp: float | None = None,
        media: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """Start from saved data and the Event dates this batch will leave."""
        self.db, self.world, self.ops = db, world, ops
        self.created, self.names, self.timing = created, names, timing
        self.ids, self.stamp = ids, stamp if stamp is not None else time.time()
        self.media = media or {}
        self.plan = SpatialPlan()
        self.converter = calendar_converter(db)
        self.index = 0
        self._declared = {
            op["temp_id"]: index
            for index, op in reversed(list(enumerate(ops)))
            if isinstance(op.get("temp_id"), str)
        }
        self._maps: dict[str, Map] = {}
        self._trees: dict[str, MapLayerNode] = {}
        self._changed_trees: list[str] = []
        self._features: dict[str, MapFeature] = {}
        self._states: dict[str, _States] = {}
        self._targets: set[str] = set()
        self._catalog: MarkerIconCatalog | None = None
        self._widths: dict[str, float] = {}

    def run(self) -> SpatialPlan:
        """Plan every map operation, then check the dates they leave behind."""
        handlers: dict[str, Callable[[dict[str, Any]], None]] = {
            "create_map": self._create_map,
            "create_map_layer": self._create_layer,
            "update_map_layer": self._update_layer,
            "create_map_feature": self._create_feature,
            "update_map_feature": self._update_feature,
            "create_map_state": self._create_state,
            "update_map_state": self._update_state,
            "remove_map_state": self._remove_state,
        }
        for index, op in enumerate(self.ops):
            name = op.get("operation")
            if name not in MAP_OPERATIONS:
                continue
            self.index = index
            with at(f"operations[{index}]"):
                self.plan.groups.update(OPERATION_GROUPS[name])
                fields = {key: value for key, value in op.items() if key != "operation"}
                handlers[name](fields)
        self._finish()
        return self.plan

    # References

    def _new(self, fields: dict[str, Any], kind: str) -> str:
        with at("temp_id"):
            temp = text(fields.pop("temp_id", None))
        require(len(temp) <= MAX_TEMP_ID, "TEMP_ID_LIMIT")
        require(temp not in self.created, "DUPLICATE_TEMP_ID")
        key = self.ids[temp] if self.ids is not None else str(uuid.uuid4())
        self.created[temp] = (kind, key)
        return key

    def _earlier(self, ref: dict[str, Any], kind: str) -> str:
        """Resolve a record that an earlier operation of this batch creates."""
        require(set(ref) <= {"temp_id", "kind"})
        temp = text(ref["temp_id"])
        found, key = self.created.get(temp, ("", ""))
        require(
            found == kind and self._declared.get(temp, self.index) < self.index,
            "INVALID_REFERENCE",
        )
        return key

    def _target(self, key: str) -> str:
        require(key not in self._targets, "DUPLICATE_TARGET")
        self._targets.add(key)
        return key

    def _changed(self, kind: str, key: str) -> None:
        if (kind, key) not in self.plan.changed:
            self.plan.changed.append((kind, key))

    def _review(self, item: Map, change: str, summary: str, **facts: Any) -> None:
        if item.id not in self.plan.map_ids:
            self.plan.map_ids.append(item.id)
        self.plan.reviews.append(
            {
                "index": self.index,
                "map_id": item.id,
                "map_name": item.name,
                "change": change,
                "summary": summary,
                "feature_id": None,
                "before": None,
                "after": None,
                "notes": [],
                **facts,
            }
        )

    # Maps and layers

    def _saved_map(self, key: str) -> Map:
        if key not in self._maps:
            item = self.db.get_map(key)
            if item is None:
                raise stale("map", key, "MISSING_MAP")
            self._maps[key] = item
        return self._maps[key]

    def _map(self, ref: Any, kind: str = "map") -> Map:
        with at("map"):
            require(isinstance(ref, dict))
            if "temp_id" in ref:
                return self._maps[self._earlier(ref, "map")]
            revision = (
                "expected_revision" if kind == "map" else "expected_layers_revision"
            )
            require(set(ref) == {"id", revision})
            return self._saved_map(
                fresh(self.db, self.world, kind, ref["id"], ref[revision])
            )

    def _tree(self, item: Map) -> MapLayerNode:
        """Return the working layer tree of a map, as the batch leaves it."""
        if item.id not in self._trees:
            self._trees[item.id] = (
                MapLayerNode.from_dict(item.layers.to_dict())
                if item.layers
                else new_layer_tree()
            )
        return self._trees[item.id]

    def _tree_changed(self, item: Map) -> None:
        if item.id not in self._changed_trees:
            self._changed_trees.append(item.id)
        self._changed("map_layers", item.id)

    def _group(self, item: Map, ref: Any, field_name: str) -> MapLayerNode:
        """Find a layer that can hold others."""
        with at(field_name):
            require(isinstance(ref, dict) and len(ref) == 1)
            if "temp_id" in ref:
                key = self._earlier(ref, "map_layer")
            else:
                require("id" in ref)
                key = text(ref["id"])
            found = locate(self._tree(item), key)
            if found is None:
                raise stale("map_layer", key, "MISSING_LAYER")
            node, _ = found
            require(node.layer_type == MAP_LAYER_TYPE_GROUP, "LAYER_NOT_GROUP")
            return node

    def _create_map(self, fields: dict[str, Any]) -> None:
        require({"name", "staged_image_id"} <= set(fields))
        require(set(fields) <= {"temp_id", "name", "staged_image_id", "description"})
        key = self._new(fields, "map")
        name = _name(fields["name"])
        description = fields.get("description", "")
        require(isinstance(description, str))
        with at("staged_image_id"):
            token = text(fields["staged_image_id"])
            require(token not in self.plan.backgrounds, "IMAGE_LIMIT")
        facts = self.media.get(token, {})
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "map"
        suffix = _EXTENSIONS.get(facts.get("format", ""), ".png")
        item = Map(
            name=name,
            image_path=f"assets/maps/{slug}_{key[:8]}{suffix}",
            id=key,
            description=description,
            created_at=self.stamp,
            modified_at=self.stamp,
        )
        self._maps[key] = item
        self._widths[key] = float(facts.get("width", 0))
        command = CreateMapCommand(item.to_dict())
        self.plan.backgrounds[token] = command
        self.plan.commands.append(command)
        self._changed("map", key)
        self._review(item, "new_map", f"New map “{name}”", background=token)

    def _layer_fields(self, node: MapLayerNode, fields: dict[str, Any]) -> list[str]:
        """Apply display settings to a working node and describe them."""
        done = []
        if "name" in fields:
            name = _name(fields["name"])
            if name != node.name:
                done.append(f"name “{node.name}” → “{name}”")
            node.name = name
        for key, label in (
            ("visible", "visible"),
            ("mutually_exclusive", "one layer at a time"),
        ):
            if key in fields:
                require(type(fields[key]) is bool)
                require(
                    key == "visible" or node.layer_type == MAP_LAYER_TYPE_GROUP,
                    "LAYER_NOT_GROUP",
                )
                setattr(node, key, fields[key])
                done.append(f"{label}: {'on' if fields[key] else 'off'}")
        if "opacity" in fields:
            value = fields["opacity"]
            require(type(value) in (int, float) and 0 <= value <= 1)
            node.opacity = float(value)
            done.append(f"opacity: {value:.0%}")
        if "notes" in fields:
            notes = fields["notes"]
            require(isinstance(notes, str) and len(notes) <= _MAX_NOTES)
            node.attributes["notes"] = notes
            done.append("notes")
        return done

    @staticmethod
    def _place(
        node: MapLayerNode, parent: MapLayerNode, fields: dict[str, Any]
    ) -> None:
        index = fields.get("index")
        require(index is None or type(index) is int and index >= 0)
        insert(parent, node, index)

    @staticmethod
    def _show_alone(node: MapLayerNode, parent: MapLayerNode) -> None:
        """Keep the rule that such a group shows only one of its layers."""
        if parent.mutually_exclusive and node.visible:
            for sibling in parent.children:
                if sibling is not node:
                    sibling.visible = False

    def _create_layer(self, fields: dict[str, Any]) -> None:
        require({"map", "name"} <= set(fields))
        require(set(fields) <= _LAYER_FIELDS | {"temp_id", "map"})
        key = self._new(fields, "map_layer")
        item = self._map(fields["map"], "map_layers")
        root = self._tree(item)
        parent = (
            self._group(item, fields["parent"], "parent")
            if "parent" in fields
            else root
        )
        node = MapLayerNode(_name(fields["name"]), MAP_LAYER_TYPE_GROUP, id=key)
        self._layer_fields(node, fields)
        self._place(node, parent, fields)
        self._show_alone(node, parent)
        self._tree_changed(item)
        place = "" if parent is root else f" in “{parent.name}”"
        self._review(item, "new_layer", f"New layer “{node.name}”{place}")

    def _update_layer(self, fields: dict[str, Any]) -> None:
        require({"id", "map"} <= set(fields))
        require(set(fields) <= _LAYER_FIELDS | {"id", "map"})
        require(set(fields) & _LAYER_FIELDS)
        item = self._map(fields["map"], "map_layers")
        root = self._tree(item)
        key = self._target(text(fields["id"]))
        found = locate(root, key)
        if found is None:
            raise stale("map_layer", key, "MISSING_LAYER")
        node, parent = found
        moved = bool({"parent", "index"} & set(fields))
        require(parent is not None, "LAYER_PROTECTED")
        assert parent is not None
        require(not node.locked, "FEATURE_LOCKED")
        if node.layer_type == MAP_LAYER_TYPE_BASEMAP:
            require(not moved and "name" not in fields, "LAYER_PROTECTED")
        owners = {feature.object_id for feature in self._map_features(item.id)} | {
            feature.id for feature in self._map_features(item.id)
        }
        # A feature's layer carries its label, which update_map_feature changes.
        require("name" not in fields or key not in owners, "LAYER_PROTECTED")
        before = node.name
        done = self._layer_fields(node, fields)
        if moved:
            goal = (
                self._group(item, fields["parent"], "parent")
                if "parent" in fields
                else parent
            )
            require(goal not in [part for part, _ in walk(node)], "INVALID_REFERENCE")
            parent.children.remove(node)
            self._place(node, goal, fields)
            row = goal.children.index(node) + 1
            done.append(
                f"position {row}" + ("" if goal is root else f" in “{goal.name}”")
            )
            parent = goal
        if {"visible", "parent"} & set(fields):
            self._show_alone(node, parent)
        self._tree_changed(item)
        self._review(item, "layer_change", f"Layer “{before}”: {', '.join(done)}")

    # Features

    def _map_features(self, map_id: str) -> list[MapFeature]:
        known = {feature.id: feature for feature in self.db.get_markers_for_map(map_id)}
        known.update(
            {key: item for key, item in self._features.items() if item.map_id == map_id}
        )
        return list(known.values())

    def _feature(self, key: str) -> MapFeature:
        if key not in self._features:
            feature = self.db.get_marker(key)
            if feature is None:
                raise stale("map_feature", key, "MISSING_FEATURE")
            self._features[key] = feature
        return self._features[key]

    def _editable(self, feature: MapFeature) -> Map:
        """Respect the lock that protects a feature from edits on the map."""
        item = self._saved_map(feature.map_id)
        placed = locate_feature(self._tree(item), feature)
        require(placed is None or not placed[0].locked, "FEATURE_LOCKED")
        return item

    def _object(self, ref: Any) -> tuple[str, str]:
        with at("object"):
            require(isinstance(ref, dict) and ref.get("kind") in ("entity", "event"))
            kind = ref["kind"]
            if "temp_id" in ref:
                return kind, self._earlier(ref, kind)
            require(set(ref) == {"kind", "id", "expected_revision"})
            return kind, fresh(
                self.db, self.world, kind, ref["id"], ref["expected_revision"]
            )

    def _object_name(self, kind: str, key: str) -> str:
        if key in self.names:
            return self.names[key]
        record = self.db.get_entity(key) if kind == "entity" else self.db.get_event(key)
        return record.name if record else ""

    def _icons(self) -> MarkerIconCatalog:
        if self._catalog is None:
            self._catalog = icon_catalog(self.db)
        return self._catalog

    def _icon(self, value: Any, feature_type: str) -> str:
        require(feature_type == "point", "ICON_NEEDS_MARKER")
        definition = self._icons().resolve_id(value)
        require(definition is not None, "UNKNOWN_ICON")
        return str(value)

    def _image_width(self, item: Map) -> float:
        """Read the width that default marker sizes are based on."""
        if item.id not in self._widths:
            width = 0.0
            root = Path(self.db.get_db_file_path()).parent.resolve()
            if item.image_path:
                path = (root / item.image_path).resolve()
                if path.is_relative_to(root):
                    try:
                        with Image.open(path) as image:
                            width = float(image.width)
                    except (OSError, ValueError, Image.DecompressionBombError):
                        width = 0.0
            self._widths[item.id] = width
        return self._widths[item.id]

    def _create_feature(self, fields: dict[str, Any]) -> None:
        require({"map", "object", "feature_type"} <= set(fields))
        require(
            set(fields)
            <= {
                "temp_id",
                "map",
                "object",
                "feature_type",
                "position",
                "geometry",
                "label",
                "icon_id",
                "layer",
            }
        )
        key = self._new(fields, "map_feature")
        item = self._map(fields["map"])
        kind, owner = self._object(fields["object"])
        feature_type = fields["feature_type"]
        require(feature_type in ("point", "path", "region"))
        point = feature_type == "point"
        require(("position" in fields) is point, "GEOMETRY_TYPE")
        require(("geometry" in fields) is not point, "GEOMETRY_TYPE")
        for other in self._map_features(item.id):
            if (other.object_id, other.object_type) == (owner, kind):
                raise stale("map_feature", other.id, "OBJECT_ALREADY_ON_MAP")
        name = self._object_name(kind, owner)
        label = _name(fields["label"]) if "label" in fields else name
        geometry, notice, attributes = None, "", {}
        if point:
            with at("position"):
                x, y = _position(fields["position"])
            attributes = self._icons().new_marker_attributes(self._image_width(item))
        else:
            geometry, notice = plan_geometry(feature_type, fields["geometry"])
            x, y = calculate_feature_anchor(geometry)
        if "icon_id" in fields:
            attributes[MARKER_ICON_ID_ATTRIBUTE] = self._icon(
                fields["icon_id"], feature_type
            )
        feature = MapFeature(
            map_id=item.id,
            object_id=owner,
            object_type=kind,
            x=x,
            y=y,
            id=key,
            label=label,
            attributes=attributes,
            created_at=self.stamp,
            modified_at=self.stamp,
            feature_type=feature_type,
            geometry=geometry,
        )
        self._features[key] = feature
        group = (
            self._group(item, fields["layer"], "layer")
            if "layer" in fields
            else default_group(self._tree(item))
        )
        node = feature_node(feature, label)
        insert(group, node)
        self._show_alone(node, group)
        self._tree_changed(item)
        self.plan.commands.append(CreateMarkerCommand(feature.to_dict()))
        self._changed("map_feature", key)
        if not point:
            self._changed("map_feature_states", key)
        kind_name = "marker" if point else feature_type
        summary = f"New {kind_name} for “{name}” in layer “{group.name}”"
        icon = self._icons().resolve_attributes(attributes) if point else None
        self._review(
            item,
            "new_feature",
            summary + (f", icon “{icon.name}”" if icon else ""),
            feature_id=key,
            feature=label,
            feature_type=feature_type,
            after=geometry or {"x": x, "y": y},
            notes=[notice] if notice else [],
        )

    def _update_feature(self, fields: dict[str, Any]) -> None:
        editable = {"label", "position", "geometry", "icon_id"}
        require(set(fields) & editable)
        require(set(fields) <= editable | {"id", "expected_revision"})
        key = self._target(
            fresh(
                self.db,
                self.world,
                "map_feature",
                fields.get("id"),
                fields.get("expected_revision"),
            )
        )
        current = self._feature(key)
        item = self._editable(current)
        point = current.is_point
        require("position" not in fields or point, "GEOMETRY_TYPE")
        require(
            "geometry" not in fields or current.is_path or current.is_region,
            "GEOMETRY_TYPE",
        )
        updates: dict[str, Any] = {"modified_at": self.stamp}
        done, notice = [], ""
        shape: dict[str, Any] = {}
        if "label" in fields:
            updates["label"] = _name(fields["label"])
            done.append(f"label “{current.label}” → “{updates['label']}”")
            placed = locate_feature(self._tree(item), current)
            if placed is not None:
                placed[0].name = updates["label"]
                self._tree_changed(item)
        if "icon_id" in fields:
            chosen = self._icon(fields["icon_id"], current.feature_type)
            old = self._icons().definition_or_default(
                current.attributes.get(MARKER_ICON_ID_ATTRIBUTE)
            )
            updates["attributes"] = {
                **current.attributes,
                MARKER_ICON_ID_ATTRIBUTE: chosen,
            }
            new = self._icons().definition_or_default(chosen)
            done.append(f"icon “{old.name}” → “{new.name}”")
        if "position" in fields:
            with at("position"):
                updates["x"], updates["y"] = _position(fields["position"])
            done.append("moved")
        if "geometry" in fields:
            geometry, notice = plan_geometry(current.feature_type, fields["geometry"])
            updates["geometry"] = geometry
            updates["x"], updates["y"] = calculate_feature_anchor(geometry)
            done.append("shape corrected")
            shape = {"before": current.geometry, "after": geometry}
            if self.db.feature_geometry_repo.snapshot_by_marker(key):
                notice = f"{notice} Its dated shapes stay as they are.".strip()
        elif point:
            shape = {
                "before": {"x": current.x, "y": current.y},
                "after": {
                    "x": updates.get("x", current.x),
                    "y": updates.get("y", current.y),
                },
            }
        else:
            shape = {"before": current.geometry, "after": current.geometry}
        self._features[key] = replace(current, **updates)
        self.plan.commands.append(UpdateMarkerCommand(key, updates))
        self._changed("map_feature", key)
        self._review(
            item,
            "base_correction",
            f"Correct “{current.label}” from the start: {', '.join(done)}",
            feature_id=key,
            feature=self._features[key].label,
            feature_type=current.feature_type,
            notes=[notice] if notice else [],
            **shape,
        )

    # Dated states

    def _state_set(self, feature: MapFeature) -> _States:
        if feature.id not in self._states:
            rows = self.db.feature_geometry_repo.snapshot_by_marker(feature.id)
            # Retiming an Event moves its borders before any map operation runs.
            moved = {
                change["state_id"]: change
                for change in (self.timing.borders if self.timing else [])
            }
            for row in rows:
                change = moved.get(row["id"])
                if change is None:
                    continue
                row["effective_date"] = change["after_date"]
                row.pop("event_binding", None)
                if change["after_link"] is not None:
                    row["event_binding"] = dict(change["after_link"])
            rows.sort(key=lambda row: (row["effective_date"], row["id"]))
            self._states[feature.id] = _States(
                feature, rows, {row["id"]: deepcopy(row) for row in rows}
            )
        return self._states[feature.id]

    def _saved_state(self, fields: dict[str, Any]) -> tuple[str, _States, Map]:
        key = self._target(
            fresh(
                self.db,
                self.world,
                "map_state",
                fields.get("id"),
                fields.get("expected_revision"),
            )
        )
        found = find_state(self.db, key)
        assert found is not None
        feature = self._feature(found[0].id)
        item = self._editable(feature)
        return key, self._state_set(feature), item

    def _moment(self, timing: Any) -> tuple[float, EventBinding | None]:
        """Read exactly one timing form and calculate the date it stands for."""
        require(isinstance(timing, dict), "STATE_TIMING")
        if set(timing) == {"lore_date"}:
            day = timing["lore_date"]
            require(
                type(day) in (int, float)
                and math.isfinite(day)
                and abs(day) <= MAX_LORE_DAY,
                "STATE_TIMING",
            )
            return float(day), None
        require(
            {"event", "endpoint"}
            <= set(timing)
            <= {"event", "endpoint", "offset_seconds"},
            "STATE_TIMING",
        )
        ref = timing["event"]
        with at("timing.event"):
            require(isinstance(ref, dict), "STATE_TIMING")
            if "temp_id" in ref:
                event_id = self._earlier(ref, "event")
            else:
                require(set(ref) == {"id", "expected_revision"}, "STATE_TIMING")
                event_id = fresh(
                    self.db, self.world, "event", ref["id"], ref["expected_revision"]
                )
        try:
            link = EventBinding(
                event_id, timing["endpoint"], timing.get("offset_seconds", 0)
            )
        except ValueError as exc:
            raise _refused("STATE_TIMING", str(exc)) from exc
        if self.timing is not None and self.timing.after is not None:
            found = exact_event_date(
                self.timing.after, event_id, link.endpoint, link.offset_seconds
            )
        else:
            found = resolve_bindings(self.db, [link])[link]
        if found.date is None:
            raise _refused("EVENT_DATE_UNAVAILABLE", found.reason)
        return found.date, link

    def _when(self, row: dict[str, Any]) -> str:
        moment = format_moment(row["effective_date"], self.converter)
        link = row.get("event_binding")
        if link is None:
            return moment
        name = self._object_name("event", link["event_id"]) or "a missing Event"
        return f"{moment} ({describe_link(EventBinding.from_dict(link), name)})"

    def _shown(self, states: _States, day: float, without: str = "") -> Geometry:
        """Return the shape in effect at a date, as the batch leaves it."""
        return resolve_feature_geometry(
            states.feature,
            [
                FeatureGeometryState.from_dict(row)
                for key, row in states.rows.items()
                if key != without
            ],
            day,
        ).geometry

    def _state_review(
        self,
        item: Map,
        states: _States,
        change: str,
        summary: str,
        date: str,
        **facts: Any,
    ) -> None:
        self._review(
            item,
            change,
            summary,
            feature_id=states.feature.id,
            feature=states.feature.label,
            feature_type=states.feature.feature_type,
            date=date,
            **facts,
        )

    def _create_state(self, fields: dict[str, Any]) -> None:
        require(set(fields) == {"temp_id", "feature", "geometry", "timing"})
        key = self._new(fields, "map_state")
        ref = fields["feature"]
        with at("feature"):
            require(isinstance(ref, dict))
            if "temp_id" in ref:
                feature = self._features[self._earlier(ref, "map_feature")]
            else:
                require(set(ref) == {"id", "expected_states_revision"})
                feature = self._feature(
                    fresh(
                        self.db,
                        self.world,
                        "map_feature_states",
                        ref["id"],
                        ref["expected_states_revision"],
                    )
                )
            require(feature.is_path or feature.is_region, "GEOMETRY_TYPE")
        item = self._editable(feature)
        states = self._state_set(feature)
        geometry, notice = plan_geometry(feature.feature_type, fields["geometry"])
        day, link = self._moment(fields["timing"])
        before = self._shown(states, day)
        x, y = calculate_feature_anchor(geometry)
        states.rows[key] = FeatureGeometryState(
            feature.id, day, geometry, x, y, key, self.stamp, self.stamp, link
        ).to_dict()
        states.placed[key] = self.index
        states.touched.add(key)
        when = self._when(states.rows[key])
        self._state_review(
            item,
            states,
            "new_state",
            f"“{feature.label}” changes shape on {when}",
            when,
            before=before,
            after=geometry,
            notes=[notice] if notice else [],
        )

    def _update_state(self, fields: dict[str, Any]) -> None:
        require(set(fields) & {"geometry", "timing"})
        require(
            set(fields)
            <= {
                "id",
                "expected_revision",
                "expected_states_revision",
                "geometry",
                "timing",
            }
        )
        key, states, item = self._saved_state(fields)
        # Another state may already use the new time, so its set must be known.
        require(
            "timing" not in fields or "expected_states_revision" in fields,
            "STATES_REVISION_REQUIRED",
        )
        if "expected_states_revision" in fields:
            fresh(
                self.db,
                self.world,
                "map_feature_states",
                states.feature.id,
                fields["expected_states_revision"],
            )
        row = states.rows[key]
        old, when, notice, done = deepcopy(row), self._when(row), "", []
        if "geometry" in fields:
            geometry, notice = plan_geometry(
                states.feature.feature_type, fields["geometry"]
            )
            row["geometry"] = geometry
            row["anchor_x"], row["anchor_y"] = calculate_feature_anchor(geometry)
            done.append("shape corrected")
        if "timing" in fields:
            day, link = self._moment(fields["timing"])
            row["effective_date"] = day
            row.pop("event_binding", None)
            if link is not None:
                row["event_binding"] = link.to_dict()
            states.placed[key] = self.index
            done.append(f"date {when} → {self._when(row)}")
        row["modified_at"] = self.stamp
        states.touched.add(key)
        self._state_review(
            item,
            states,
            "state_retime" if "timing" in fields else "state_correction",
            f"Correct the “{states.feature.label}” shape of {when}: {', '.join(done)}",
            self._when(row),
            before=old["geometry"],
            after=row["geometry"],
            notes=[notice] if notice else [],
        )

    def _remove_state(self, fields: dict[str, Any]) -> None:
        require(set(fields) == {"id", "expected_revision"})
        key, states, item = self._saved_state(fields)
        row = states.rows[key]
        after = self._shown(states, row["effective_date"], without=key)
        when = self._when(row)
        del states.rows[key]
        states.touched.add(key)
        self._state_review(
            item,
            states,
            "state_removal",
            f"Remove the “{states.feature.label}” shape of {when}. "
            "The earlier shape stays in effect.",
            when,
            before=row["geometry"],
            after=after,
        )

    # Completion

    def _check_times(self, states: _States) -> None:
        """Refuse a time that this batch gives to two shapes of one feature."""
        by_second: dict[int, list[str]] = {}
        for key, row in states.rows.items():
            by_second.setdefault(lore_second(row["effective_date"]), []).append(key)
        temporary = {key: temp for temp, (_, key) in self.created.items()}
        for keys in by_second.values():
            chosen = [key for key in keys if key in states.placed]
            if len(keys) == 1 or not chosen:
                continue
            latest = max(chosen, key=lambda key: states.placed[key])
            when = format_moment(states.rows[latest]["effective_date"], self.converter)
            failure = _refused(
                "STATE_TIME_TAKEN",
                f"Another shape of this feature already starts on {when}.",
            )
            failure.conflicts = [
                {
                    "kind": "map_state",
                    "id": temporary.get(key, key),
                    "temporary": key in temporary,
                    "effective_date": states.rows[key]["effective_date"],
                    "reason_code": "STATE_TIME_TAKEN",
                }
                for key in keys
                if key != latest
            ]
            with at(f"operations[{states.placed[latest]}]"):
                raise failure

    def _state_commands(self, states: _States) -> list[BaseCommand]:
        """Build complete replacements, detaching a date before changing it."""
        feature, before = states.feature, states.saved
        commands: list[BaseCommand] = []
        title = f"Update dated geometry of {feature.label}"
        detached = {
            row["id"]
            for row in before
            if "event_binding" in row
            and row["id"] in states.rows
            and "event_binding" not in states.rows[row["id"]]
            and states.rows[row["id"]]["effective_date"] != row["effective_date"]
        }
        if detached:
            middle = [
                {
                    key: value
                    for key, value in row.items()
                    if key != "event_binding" or row["id"] not in detached
                }
                for row in before
            ]
            commands.append(
                ReplaceFeatureGeometryStatesCommand(
                    feature.map_id, feature.id, before, middle, title
                )
            )
            before = middle
        after = sorted(
            states.rows.values(), key=lambda row: (row["effective_date"], row["id"])
        )
        commands.append(
            ReplaceFeatureGeometryStatesCommand(
                feature.map_id, feature.id, before, after, title
            )
        )
        return commands

    def _finish(self) -> None:
        plan = self.plan
        for map_id in self._changed_trees:
            plan.commands.append(
                UpdateLayerTreeCommand(map_id, self._trees[map_id].to_dict())
            )
        for states in self._states.values():
            if not states.touched:
                continue
            self._check_times(states)
            plan.commands.extend(self._state_commands(states))
            self._changed("map_feature_states", states.feature.id)
            for key in states.rows:
                if key in states.touched:
                    self._changed("map_state", key)

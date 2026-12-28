"""Find and place nodes in a saved layer tree, without any Qt model."""

from __future__ import annotations

from collections.abc import Iterator

from src.core.map import MapLayerNode
from src.core.map_constants import (
    MAP_LAYER_BASEMAP_NODE_ID,
    MAP_LAYER_DEFAULT_GROUP_NAME,
    MAP_LAYER_TYPE_BASEMAP,
    MAP_LAYER_TYPE_GROUP,
    MAP_LAYER_TYPE_MARKER,
    MAP_LAYER_TYPE_PATH,
    MAP_LAYER_TYPE_REGION,
)
from src.core.marker import MapFeature

_FEATURE_LAYERS = {"path": MAP_LAYER_TYPE_PATH, "region": MAP_LAYER_TYPE_REGION}


def new_layer_tree() -> MapLayerNode:
    """Build the tree that the map view creates for a map without one."""
    return MapLayerNode(
        "Root",
        MAP_LAYER_TYPE_GROUP,
        children=[
            MapLayerNode(MAP_LAYER_DEFAULT_GROUP_NAME, MAP_LAYER_TYPE_GROUP),
            MapLayerNode(
                "Base Map", MAP_LAYER_TYPE_BASEMAP, id=MAP_LAYER_BASEMAP_NODE_ID
            ),
        ],
    )


def walk(
    root: MapLayerNode,
) -> Iterator[tuple[MapLayerNode, MapLayerNode | None]]:
    """Visit every saved node before its children, with its parent."""
    pending: list[tuple[MapLayerNode, MapLayerNode | None]] = [(root, None)]
    while pending:
        node, parent = pending.pop()
        yield node, parent
        pending.extend(
            (child, node) for child in reversed(node.children) if not child.virtual
        )


def locate(
    root: MapLayerNode | None, node_id: str
) -> tuple[MapLayerNode, MapLayerNode | None] | None:
    """Return a node and its parent, if the tree contains it."""
    if root is None:
        return None
    return next((pair for pair in walk(root) if pair[0].id == node_id), None)


def locate_feature(
    root: MapLayerNode | None, feature: MapFeature
) -> tuple[MapLayerNode, MapLayerNode | None] | None:
    """Return the node of a map feature and its parent.

    The map view identifies a feature's node by the linked object. Some older
    trees use the ID of the feature itself.
    """
    return locate(root, feature.object_id) or locate(root, feature.id)


def default_group(root: MapLayerNode) -> MapLayerNode:
    """Return the group for features without a chosen layer, adding it if needed."""
    for child in root.children:
        if (
            child.layer_type == MAP_LAYER_TYPE_GROUP
            and child.name == MAP_LAYER_DEFAULT_GROUP_NAME
        ):
            return child
    group = MapLayerNode(MAP_LAYER_DEFAULT_GROUP_NAME, MAP_LAYER_TYPE_GROUP)
    insert(root, group)
    return group


def insert(parent: MapLayerNode, node: MapLayerNode, index: int | None = None) -> None:
    """Add a node to a group. The base map always stays last."""
    end = len(parent.children)
    if end and parent.children[-1].layer_type == MAP_LAYER_TYPE_BASEMAP:
        end -= 1
    parent.children.insert(end if index is None else min(index, end), node)


def feature_node(feature: MapFeature, name: str) -> MapLayerNode:
    """Build the layer node under which the map view shows a feature."""
    return MapLayerNode(
        name,
        _FEATURE_LAYERS.get(feature.feature_type, MAP_LAYER_TYPE_MARKER),
        id=feature.object_id,
    )

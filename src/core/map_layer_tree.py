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


class LayerTreeIndex:
    """Find nodes of a tree without searching it for every lookup.

    The tree may be edited directly, so each cached step up to the root is
    checked before it is used, and the index is rebuilt when one is outdated.
    """

    def __init__(self, root: MapLayerNode) -> None:
        """Index the tree below ``root`` on first use."""
        self.root = root
        self.rebuilds = 0
        self._places: dict[int, tuple[MapLayerNode, MapLayerNode, int]] = {}
        self._ids: dict[str, MapLayerNode] = {}

    def _rebuild(self) -> None:
        self.rebuilds += 1
        self._places = {}
        self._ids = {self.root.id: self.root}
        pending = [(self.root, child, row) for row, child in _rows(self.root)]
        while pending:
            parent, node, row = pending.pop()
            self._places[id(node)] = (node, parent, row)
            # The first node in display order owns a repeated ID.
            self._ids.setdefault(node.id, node)
            pending.extend((node, child, index) for index, child in _rows(node))

    def _path(self, node: MapLayerNode) -> list[MapLayerNode] | None:
        path = [node]
        while node is not self.root:
            place = self._places.get(id(node))
            if place is None:
                return None
            found, parent, row = place
            siblings = parent.children
            if found is not node or row >= len(siblings) or siblings[row] is not node:
                return None
            path.append(parent)
            node = parent
        return path[::-1]

    def path(self, node: MapLayerNode) -> list[MapLayerNode] | None:
        """Return the nodes from the root to ``node``, if the tree holds it."""
        found = self._path(node)
        if found is None:
            self._rebuild()
            found = self._path(node)
        return found

    def parent(self, node: MapLayerNode) -> MapLayerNode | None:
        """Return the parent of ``node``; the root and strangers have none."""
        found = self.path(node)
        return found[-2] if found and len(found) > 1 else None

    def find(self, node_id: str) -> MapLayerNode | None:
        """Return the node with this ID, if the tree holds one."""
        node = self._ids.get(node_id)
        if node is None or node.id != node_id or self._path(node) is None:
            self._rebuild()
            node = self._ids.get(node_id)
        return node


def _rows(node: MapLayerNode) -> Iterator[tuple[int, MapLayerNode]]:
    """Number the children, last first, so that a stack visits them in order."""
    return reversed(list(enumerate(node.children)))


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

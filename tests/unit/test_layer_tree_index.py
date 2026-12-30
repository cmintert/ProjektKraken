"""The layer tree index follows direct edits and stays cheap on large maps."""

import pytest

from src.core.map import MapLayerNode
from src.core.map_layer_tree import LayerTreeIndex
from src.gui.widgets.map.map_layer_model import MapLayerModel

pytestmark = pytest.mark.ci_fast


def node(name, *children):
    kind = "group" if children else "region"
    return MapLayerNode(name, kind, id=name, children=list(children))


def test_index_follows_direct_edits():
    """Callers edit child lists without telling the index."""
    site, other = node("site"), node("other")
    left, right = node("left", site), node("right", other)
    root = node("root", left, right)
    index = LayerTreeIndex(root)
    assert index.path(site) == [root, left, site]

    right.children.insert(0, left.children.pop())
    assert index.parent(site) is right
    assert index.parent(other) is right

    root.children.remove(right)
    assert index.parent(site) is None and index.find("site") is None
    assert index.find("left") is left and index.parent(root) is None

    fresh = node("new")
    left.children.append(fresh)
    assert index.find("new") is fresh


def test_a_repeated_id_means_the_first_node_in_display_order():
    first, second = node("twin"), node("twin")
    root = node("root", node("group", first), second)
    assert LayerTreeIndex(root).find("twin") is first


def test_temporal_refresh_indexes_a_large_tree_once(qapp):
    """One search of the tree per layer froze the app at a few hundred layers."""
    leaves = [node(f"f{i}") for i in range(500)]
    model = MapLayerModel(node("root", node("group", *leaves)))
    model.set_current_time(5.0)
    assert model.vector_temporal_counts() == (500, 0)
    model.compute_visibility(1.0, current_time=5.0)
    assert all(model.find_node_by_id(leaf.id) is leaf for leaf in leaves)
    assert model._tree_index.rebuilds == 1

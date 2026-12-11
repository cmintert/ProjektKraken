"""Serializable placement intent shared by Longform authoring surfaces."""

from typing import Literal, TypedDict

PlacementMode = Literal["before", "after", "inside", "root"]


class LongformPlacement(TypedDict):
    """Destination and the parent context visible when the move was requested."""

    mode: PlacementMode
    target_table: str | None
    target_id: str | None
    target_parent_id: str | None
    adjacent: bool

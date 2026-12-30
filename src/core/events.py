"""Core Events Module.

Defines the Event dataclass representing points or spans in time.

The Event class is the fundamental unit of the timeline, supporting:
- Precise chronological data from cosmic to seconds scale
- Flexible JSON attributes for world-specific data
- Automatic ID generation and timestamp tracking
"""

import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict

if TYPE_CHECKING:
    from src.core.temporal_expression import TemporalExpression


@dataclass
class Event:
    """Represents a specific point or span in time.

    Core unit of the Timeline.
    """

    name: str
    lore_date: float | None
    description: str = ""
    type: str = "generic"
    lore_duration: float | None = 0.0
    attributes: Dict[str, Any] = field(default_factory=dict)

    # Metadata
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: float = field(default_factory=time.time)
    modified_at: float = field(default_factory=time.time)

    def require_date(self) -> float:
        """Return a usable coordinate or reject dated work on an unplaced Event."""
        if self.lore_date is None:
            raise ValueError(f"Event '{self.name}' has no resolved start date")
        return self.lore_date

    @property
    def is_recurring(self) -> bool:
        """Whether this ordinary Event carries a schedule, including opaque versions."""
        return "_recurrence" in self.attributes

    def date_sort_key(self) -> tuple[bool, float]:
        """Order unplaced Events after dated Events without assigning them a date."""
        return (
            self.lore_date is None,
            self.lore_date if self.lore_date is not None else float("inf"),
        )

    @property
    def start_follows_event(self) -> bool:
        """Expose the source mode for deliberate editing affordances."""
        return (
            self.attributes.get("_temporal_v2", {})
            .get("timing", {})
            .get("start", {})
            .get("kind")
            == "event"
        )

    def to_dict(self) -> Dict[str, Any]:
        """Converts the Event instance to a dictionary for storage or serialization.

        Returns:
            Dict[str, Any]: A dictionary containing all the event's data,
                            strictly typed keys.

        """
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "lore_date": self.lore_date,
            "lore_duration": self.lore_duration,
            "description": self.description,
            "attributes": self.attributes,
            "created_at": self.created_at,
            "modified_at": self.modified_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Event":
        """Creates an Event instance from a dictionary.

        Args:
            data (Dict[str, Any]): A dictionary containing event data.

        Returns:
            Event: A new Event instance populated with the data.

        """
        # Create a shallow copy to avoid modifying input
        d = data.copy()
        # Extract fields that might be in 'attributes' if using a flat structure,
        # but here we expect the DB Service to provide them structured.
        if "attributes" in d and not d["attributes"]:
            d["attributes"] = {}  # Older worlds may store no attributes at all.
        return cls(**d)

    @property
    def temporal_anchor_id(self) -> str:
        """Stable identity for shared transition boundaries."""
        return f"event:{self.id}"

    @property
    def temporal_expression(self) -> "TemporalExpression | None":
        """Semantic assertion; absent metadata explicitly denotes a legacy instant."""
        from src.core.temporal_expression import expression_from_attributes

        return expression_from_attributes(self.attributes)

    @property
    def tags(self) -> list[str]:
        """Returns the list of tags for this event.

        Tags are stored in the attributes dict under the "_tags" key.

        Returns:
            list[str]: List of tag strings.

        """
        return self.attributes.get("_tags", [])

    @tags.setter
    def tags(self, value: list[str]) -> None:
        """Sets the tags for this event.

        Args:
            value (list[str]): List of tag strings.

        """
        self.attributes["_tags"] = value

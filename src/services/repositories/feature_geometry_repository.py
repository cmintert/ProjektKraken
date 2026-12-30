"""Persistence for dated path and region geometry states."""

from __future__ import annotations

import dataclasses
import json
import math
from typing import Any, Sequence

from src.core.event_binding import lore_second
from src.core.feature_geometry_state import (
    FeatureGeometryState,
    calculate_feature_anchor,
    same_geometry,
    validate_feature_geometry,
)
from src.services.repositories.base_repository import BaseRepository

_INSERT_STATE = """
    INSERT INTO feature_geometry_states
        (id, marker_id, effective_date, geometry, anchor_x, anchor_y,
         created_at, modified_at, anchor_event_id, anchor_endpoint,
         anchor_offset_seconds)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


_LINKED_STATES = """
    SELECT s.id, s.marker_id, s.effective_date, s.anchor_event_id,
           s.anchor_endpoint, s.anchor_offset_seconds, m.map_id, m.feature_type,
           maps.name AS map_name,
           COALESCE(NULLIF(m.label, ''), en.name, ev.name, maps.name) AS name
    FROM feature_geometry_states AS s
    JOIN markers AS m ON m.id = s.marker_id
    JOIN maps ON maps.id = m.map_id
    LEFT JOIN entities AS en ON en.id = m.object_id
    LEFT JOIN events AS ev ON ev.id = m.object_id
"""

# Outside every supported date, and far enough apart to stay distinct.
_PARKED_DATE_STEP = 1e200


class FeatureGeometryConflictError(RuntimeError):
    """Raised when persisted geometry states changed after editing began."""


class FeatureGeometryRepository(BaseRepository):
    """Read and atomically replace dated geometry states."""

    def get_states(self, marker_id: str) -> list[FeatureGeometryState]:
        """Return one marker's states in effective-date order."""
        connection = self._require_connection()
        rows = connection.execute(
            """
            SELECT * FROM feature_geometry_states
            WHERE marker_id = ?
            ORDER BY effective_date, id
            """,
            (marker_id,),
        ).fetchall()
        return [self._state_from_row(row) for row in rows]

    def get_states_for_map(self, map_id: str) -> list[dict[str, Any]]:
        """Return JSON-safe state snapshots for every marker on one map."""
        connection = self._require_connection()
        rows = connection.execute(
            """
            SELECT s.*
            FROM feature_geometry_states AS s
            JOIN markers AS m ON m.id = s.marker_id
            WHERE m.map_id = ?
            ORDER BY s.marker_id, s.effective_date, s.id
            """,
            (map_id,),
        ).fetchall()
        return [self._state_from_row(row).to_dict() for row in rows]

    def linked_features(self) -> list[dict[str, Any]]:
        """Return every feature that follows an Event, with all of its states.

        Fixed states are included because a moved one could collide with them.
        """
        rows = self._require_connection().execute(
            _LINKED_STATES
            + """
            WHERE s.marker_id IN (
                SELECT marker_id FROM feature_geometry_states
                WHERE anchor_event_id IS NOT NULL
            )
            ORDER BY s.marker_id, s.effective_date, s.id
            """
        )
        features: list[dict[str, Any]] = []
        for row in rows:
            if not features or features[-1]["marker_id"] != row["marker_id"]:
                features.append(
                    {
                        key: row[key]
                        for key in (
                            "marker_id",
                            "map_id",
                            "map_name",
                            "name",
                            "feature_type",
                        )
                    }
                    | {"states": []}
                )
            features[-1]["states"].append(
                {
                    "id": row["id"],
                    "date": row["effective_date"],
                    "link": self._link_from_row(row),
                }
            )
        return features

    def links_to_event(self, event_id: str) -> list[dict[str, Any]]:
        """Return the states that follow one Event, grouped by map and feature."""
        rows = self._require_connection().execute(
            _LINKED_STATES
            + """
            WHERE s.anchor_event_id = ?
            ORDER BY maps.name, name, s.marker_id, s.effective_date, s.id
            """,
            (event_id,),
        )
        return [
            {
                "state_id": row["id"],
                "marker_id": row["marker_id"],
                "map_id": row["map_id"],
                "map_name": row["map_name"],
                "name": row["name"],
                "feature_type": row["feature_type"],
                "date": row["effective_date"],
                "link": self._link_from_row(row),
            }
            for row in rows
        ]

    def has_links(self) -> bool:
        """Whether any state in this world follows an Event."""
        return (
            self._require_connection()
            .execute(
                "SELECT 1 FROM feature_geometry_states "
                "WHERE anchor_event_id IS NOT NULL LIMIT 1"
            )
            .fetchone()
            is not None
        )

    def apply_link_changes(
        self, changes: Sequence[dict[str, Any]], *, reverse: bool = False
    ) -> None:
        """Write recorded dates and links of single states, and nothing else.

        Geometry, anchors and modification times stay as stored. Each change
        names its expected current values, so history never overwrites a state
        that was edited since.

        Args:
            changes: Records with state_id and before/after date and link.
            reverse: Restore the before values instead.

        Raises:
            FeatureGeometryConflictError: If a state no longer has the values
                the change was calculated from.
        """
        old, new = ("after", "before") if reverse else ("before", "after")
        with self.transaction() as connection:
            for change in changes:
                row = connection.execute(
                    "SELECT effective_date, anchor_event_id, anchor_endpoint, "
                    "anchor_offset_seconds FROM feature_geometry_states "
                    "WHERE id = ?",
                    (change["state_id"],),
                ).fetchone()
                if (
                    row is None
                    or row["effective_date"] != change[f"{old}_date"]
                    or self._link_from_row(row) != change[f"{old}_link"]
                ):
                    raise FeatureGeometryConflictError(
                        "A border or path changed since this was calculated."
                    )
            # States of one feature may swap places; park them before placing.
            moved = [
                change
                for change in changes
                if change["before_date"] != change["after_date"]
            ]
            connection.executemany(
                "UPDATE feature_geometry_states SET effective_date = ? WHERE id = ?",
                [
                    (index * _PARKED_DATE_STEP, change["state_id"])
                    for index, change in enumerate(moved, start=1)
                ],
            )
            connection.executemany(
                "UPDATE feature_geometry_states SET effective_date = ?, "
                "anchor_event_id = ?, anchor_endpoint = ?, "
                "anchor_offset_seconds = ? WHERE id = ?",
                [
                    (
                        change[f"{new}_date"],
                        *(
                            (change[f"{new}_link"] or {}).get(key)
                            for key in ("event_id", "endpoint", "offset_seconds")
                        ),
                        change["state_id"],
                    )
                    for change in changes
                ],
            )

    def snapshot_by_marker(self, marker_id: str) -> list[dict[str, Any]]:
        """Return an exact JSON-safe snapshot for reversible operations."""
        return [state.to_dict() for state in self.get_states(marker_id)]

    def replace_marker_states(
        self,
        marker_id: str,
        replacement: Sequence[FeatureGeometryState | dict[str, Any]],
        *,
        expected_snapshot: list[dict[str, Any]] | None = None,
        replay: bool = False,
    ) -> list[dict[str, Any]]:
        """Atomically replace all states belonging to one marker.

        Only geometry that differs from the stored state with the same ID is
        validated, so an invalid outline from an older build does not block
        edits to other states. Unchanged geometry keeps its stored text, because
        decoding drops what older builds may have written beside x and y.

        Event links are stored as given. The calling command must check them.

        Args:
            marker_id: The feature whose states are replaced.
            replacement: The complete new set of states.
            expected_snapshot: Reject the write unless this is still stored.
            replay: Restore recorded history exactly, without new geometry rules.
        """
        connection = self._require_connection()
        marker_row = connection.execute(
            "SELECT feature_type FROM markers WHERE id = ?", (marker_id,)
        ).fetchone()
        if marker_row is None:
            raise ValueError(f"Marker not found: {marker_id}")
        feature_type = str(marker_row["feature_type"])
        stored = {state.id: state for state in self.get_states(marker_id)}
        payloads = self._stored_payloads(marker_id)
        prepared: list[tuple[FeatureGeometryState, str]] = []
        dates: set[float] = set()
        ids: set[str] = set()
        for raw in replacement:
            if isinstance(raw, FeatureGeometryState):
                state_id, geometry = raw.id, raw.geometry
            else:
                state_id, geometry = str(raw.get("id")), raw["geometry"]
            previous = stored.get(state_id)
            unchanged = previous is not None and same_geometry(
                geometry, previous.geometry
            )
            if not unchanged and not replay:
                # Check the payload as received; decoding would hide its faults.
                validate_feature_geometry(feature_type, geometry)
            state = (
                raw
                if isinstance(raw, FeatureGeometryState)
                else FeatureGeometryState.from_dict(raw)
            )
            if state.marker_id != marker_id:
                raise ValueError("Every state must belong to the replaced marker.")
            if not math.isfinite(state.effective_date):
                raise ValueError("Geometry-state dates must be finite.")
            if state.effective_date in dates:
                raise ValueError("A feature cannot have two states on the same date.")
            if state.id in ids:
                raise ValueError("Geometry-state IDs must be unique.")
            if replay:
                anchor_x, anchor_y = state.anchor_x, state.anchor_y
            elif previous is not None and unchanged:
                anchor_x, anchor_y = previous.anchor_x, previous.anchor_y
            else:
                anchor_x, anchor_y = calculate_feature_anchor(state.geometry)
            prepared.append(
                (
                    dataclasses.replace(state, anchor_x=anchor_x, anchor_y=anchor_y),
                    payloads[state.id] if unchanged else json.dumps(state.geometry),
                )
            )
            dates.add(state.effective_date)
            ids.add(state.id)
        if not replay:
            self._reject_simultaneous([state for state, _ in prepared], stored)

        with self.transaction() as conn:
            current = self.snapshot_by_marker(marker_id)
            if expected_snapshot is not None and current != expected_snapshot:
                raise FeatureGeometryConflictError(
                    "Geometry states changed after this edit began."
                )
            conn.execute(
                "DELETE FROM feature_geometry_states WHERE marker_id = ?",
                (marker_id,),
            )
            conn.executemany(
                _INSERT_STATE,
                [self._row(state, payload) for state, payload in prepared],
            )
        return self.snapshot_by_marker(marker_id)

    def _stored_payloads(self, marker_id: str) -> dict[str, str]:
        """Return the undecoded geometry text of each state."""
        rows = self._require_connection().execute(
            "SELECT id, geometry FROM feature_geometry_states WHERE marker_id = ?",
            (marker_id,),
        )
        return {str(row["id"]): row["geometry"] for row in rows}

    def restore_snapshot(self, snapshot: dict[str, Any]) -> None:
        """Restore one exact state row after a cascading deletion."""
        state = FeatureGeometryState.from_dict(snapshot)
        connection = self._require_connection()
        connection.execute(_INSERT_STATE, self._row(state, json.dumps(state.geometry)))

    @staticmethod
    def _reject_simultaneous(
        states: Sequence[FeatureGeometryState],
        stored: dict[str, FeatureGeometryState],
    ) -> None:
        """Refuse a new or moved state in the same second as another one.

        Older worlds may hold states closer than a second. Those pairs stay
        valid until one of them moves.
        """
        by_second: dict[int, list[FeatureGeometryState]] = {}
        for state in states:
            by_second.setdefault(lore_second(state.effective_date), []).append(state)
        for group in by_second.values():
            if len(group) > 1 and any(
                state.id not in stored
                or stored[state.id].effective_date != state.effective_date
                for state in group
            ):
                raise ValueError("A feature cannot have two states in the same second.")

    @staticmethod
    def _row(state: FeatureGeometryState, payload: str) -> tuple[Any, ...]:
        """Order one state's values for the insert statement."""
        link = state.event_binding
        return (
            state.id,
            state.marker_id,
            state.effective_date,
            payload,
            state.anchor_x,
            state.anchor_y,
            state.created_at,
            state.modified_at,
            link.event_id if link else None,
            link.endpoint if link else None,
            link.offset_seconds if link else None,
        )

    @staticmethod
    def _link_from_row(row: Any) -> dict[str, Any] | None:
        # A world not yet upgraded has no link columns at all.
        if dict(row).get("anchor_event_id") is None:
            return None
        return {
            "event_id": row["anchor_event_id"],
            "endpoint": row["anchor_endpoint"],
            "offset_seconds": row["anchor_offset_seconds"],
        }

    @classmethod
    def _state_from_row(cls, row: Any) -> FeatureGeometryState:
        data = dict(row)
        data["geometry"] = json.loads(data["geometry"])
        data["event_binding"] = cls._link_from_row(data)
        return FeatureGeometryState.from_dict(data)

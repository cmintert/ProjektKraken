"""Persistence for dated path and region geometry states."""

from __future__ import annotations

import dataclasses
import json
import math
from typing import Any, Sequence

from src.core.feature_geometry_state import (
    FeatureGeometryState,
    calculate_feature_anchor,
    lore_second,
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
    def _state_from_row(row: Any) -> FeatureGeometryState:
        data = dict(row)
        data["geometry"] = json.loads(data["geometry"])
        if data.get("anchor_event_id") is not None:
            data["event_binding"] = {
                "event_id": data["anchor_event_id"],
                "endpoint": data["anchor_endpoint"],
                "offset_seconds": data["anchor_offset_seconds"],
            }
        return FeatureGeometryState.from_dict(data)

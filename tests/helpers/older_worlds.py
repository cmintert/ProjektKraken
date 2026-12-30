"""Turn current-schema test worlds into layouts that older builds wrote."""

import sqlite3

from src.services.migrations import steps


def remove_event_links(conn: sqlite3.Connection) -> None:
    """Rebuild the empty dated-outline table as it was before schema 13."""
    table = "feature_geometry_states"
    assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    conn.execute(f"DROP TABLE {table}")
    for statement in steps.schema_statements(steps.EVENT_BOUND_GEOMETRY_VERSION - 1):
        if f"EXISTS {table}" in statement or f"ON {table}" in statement:
            conn.execute(statement)

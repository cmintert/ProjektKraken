"""Append-only world-local request revisions and receipts."""

import json
import sqlite3
from typing import Any

from src.core.mcp_access import McpFailure


class Changes:
    """Use only the current worker transaction."""

    def __init__(self, conn: sqlite3.Connection, world: str) -> None:
        """Scope all queries by manifest identity."""
        self.conn = conn
        self.world = world

    def latest(self, client: str, key: str) -> dict[str, Any] | None:
        """Recover the latest decision, independent of history traversal."""
        row = self.conn.execute(
            "SELECT payload FROM mcp_changes WHERE world=? AND client=? AND request_key=? ORDER BY revision DESC LIMIT 1",
            (self.world, client, key),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def append(self, row: dict[str, Any]) -> None:
        """Require the exact previously observed revision."""
        latest = self.latest(row["client"], row["key"])
        if (latest or {}).get("revision", 0) + 1 != row["revision"] or (
            latest and latest["outcome"] in ("committed", "rejected")
        ):
            raise McpFailure("CONFLICT", "STALE_PROPOSAL")
        self.conn.execute(
            "INSERT INTO mcp_changes VALUES(?,?,?,?,?,?)",
            (
                self.world,
                row["client"],
                row["key"],
                row["revision"],
                row["outcome"],
                json.dumps(row, allow_nan=False),
            ),
        )

    def pending(self, client: str = "") -> list[dict[str, Any]]:
        """Only show the most recent revision of each pending proposal."""
        rows = self.conn.execute(
            """SELECT payload FROM mcp_changes AS a WHERE world=? AND (?='' OR client=?) AND state IN ('proposed','conflicted') AND NOT EXISTS
        (SELECT 1 FROM mcp_changes b WHERE b.world=a.world AND b.client=a.client AND b.request_key=a.request_key AND b.revision>a.revision) ORDER BY rowid""",
            (self.world, client, client),
        )
        return [json.loads(r[0]) for r in rows]

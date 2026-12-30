"""Read stored attributes in bulk SQL without failing on one unreadable record.

SQLite fails a whole query on malformed JSON. The repositories read such text as
empty attributes, and also accept values outside strict JSON, such as Infinity.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

READABLE_ATTRIBUTES = (
    "CASE WHEN json_valid(attributes) THEN attributes "
    "ELSE readable_attributes(attributes) END"
)


def parse_attributes(text: Any) -> dict[str, Any]:
    """Return authored attributes, or none when the text cannot be read."""
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def _strict(text: Any) -> str:
    """Return strict JSON that SQLite can query, with unusual numbers as null."""
    plain = json.loads(
        json.dumps(parse_attributes(text)), parse_constant=lambda _name: None
    )
    return json.dumps(plain)


@contextmanager
def readable_attributes(connection: sqlite3.Connection) -> Iterator[None]:
    """Allow ``READABLE_ATTRIBUTES`` in queries whose rows are fetched inside."""
    connection.create_function("readable_attributes", 1, _strict, deterministic=True)
    try:
        yield
    finally:
        connection.create_function("readable_attributes", 1, None)

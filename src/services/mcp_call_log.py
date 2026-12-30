"""One log line per assistant call, built only from fixed words and short hashes.

Arguments and results may hold names, text, paths or tokens, so nothing is copied
from them. Operation names are taken from the known list, request keys appear as
a hash, and a confirmation is only compared with the values this session issued.
"""

import hashlib
import logging
import threading
from collections import deque
from typing import Any

from src.core.mcp_access import OPERATION_GROUPS

logger = logging.getLogger(__name__)

_CHANGE_TOOLS = ("validate_changeset", "submit_changeset")
_REMEMBERED = 32


def log_outcome(tool: str, result: dict[str, Any], details: str = "") -> None:
    """Write the fixed codes of one finished call."""
    logger.info(
        "MCP call tool=%s status=%s code=%s reason=%s%s",
        tool,
        result.get("status"),
        result.get("code", "-"),
        result.get("reason_code", "-"),
        details,
    )


def _timing(result: dict[str, Any]) -> dict[str, Any]:
    data = result.get("data")
    timing = data.get("timing") if isinstance(data, dict) else None
    return timing if isinstance(timing, dict) else {}


def _operations(changeset: dict[str, Any]) -> str:
    rows = changeset.get("operations")
    names = [
        str(row.get("operation"))
        if isinstance(row, dict) and str(row.get("operation")) in OPERATION_GROUPS
        else "other"
        for row in (rows if isinstance(rows, list) else [])
    ]
    return ",".join(names) or "-"


class CallLog:
    """Describe calls, remembering which timing values validation handed out."""

    def __init__(self) -> None:
        """Start without issued values; they belong to one sharing session."""
        self._lock = threading.Lock()
        self._fingerprints: deque[str] = deque(maxlen=_REMEMBERED)
        self._plans: deque[str] = deque(maxlen=_REMEMBERED)

    def record(
        self,
        tool: str,
        arguments: dict[str, Any],
        result: dict[str, Any],
        seconds: float,
    ) -> None:
        """Log one call and keep what a later confirmation is compared with."""
        details = f" ms={round(seconds * 1000)}"
        changeset = arguments.get("changeset")
        if tool in _CHANGE_TOOLS and isinstance(changeset, dict):
            details += self._change(tool, arguments, changeset, result)
        log_outcome(tool, result, details)

    def _change(
        self,
        tool: str,
        arguments: dict[str, Any],
        changeset: dict[str, Any],
        result: dict[str, Any],
    ) -> str:
        key = str(changeset.get("idempotency_key", ""))
        text = (
            f" key={hashlib.sha256(key.encode()).hexdigest()[:8]}"
            f" ops={_operations(changeset)}"
        )
        if tool == "submit_changeset":
            mode = arguments.get("mode")
            text += f" mode={mode if mode in ('commit', 'propose') else 'other'}"
        with self._lock:
            text += f" confirmation={self._kind(changeset.get('confirmation'))}"
            timing = _timing(result)
            if tool == "validate_changeset" and timing:
                text += f" needs_review={bool(timing.get('needs_review'))}"
                for known, name in (
                    (self._fingerprints, "fingerprint"),
                    (self._plans, "plan_id"),
                ):
                    if isinstance(timing.get(name), str):
                        known.append(timing[name])
        return text

    def _kind(self, sent: object) -> str:
        if not sent:
            return "missing"
        if self._fingerprints and sent == self._fingerprints[-1]:
            return "latest_validation"
        if sent in self._fingerprints:
            return "older_validation"
        return "plan_id" if sent in self._plans else "unknown_value"

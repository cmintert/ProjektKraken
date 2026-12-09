"""Resolve WikiLink targets from detached world records."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from src.core.entities import Entity
from src.core.events import Event


class WikiLinkStatus(Enum):
    """Outcome of resolving a name or stable ID."""

    RESOLVED = "resolved"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class WikiLinkTarget:
    """Identity and canonical display metadata for a matching record."""

    id: str
    name: str
    kind: str


@dataclass(frozen=True)
class WikiLinkResolution:
    """A resolution outcome with its target or ambiguity count."""

    status: WikiLinkStatus
    target: WikiLinkTarget | None = None
    match_count: int = 0


class WikiLinkLookup:
    """Index canonical names and Entity aliases by unique record ID."""

    def __init__(self, entities: Iterable[Entity], events: Iterable[Event]) -> None:
        """Build name and stable-ID indexes from the supplied records."""
        self._by_id: dict[str, WikiLinkTarget] = {}
        self._by_name: dict[str, dict[str, WikiLinkTarget]] = defaultdict(dict)
        for entity in entities:
            target = self._add_record(entity.id, entity.name, "Entity")
            aliases = entity.attributes.get("aliases")
            if isinstance(aliases, list):
                for alias in aliases:
                    if isinstance(alias, str):
                        self._by_name[alias.casefold()][target.id] = target
        for event in events:
            self._add_record(event.id, event.name, "Event")

    def _add_record(self, identity: str, name: str, kind: str) -> WikiLinkTarget:
        target = self._by_id.setdefault(identity, WikiLinkTarget(identity, name, kind))
        self._by_name[name.casefold()][identity] = target
        return target

    def resolve(self, *, name: str | None, target_id: str | None) -> WikiLinkResolution:
        """Resolve an explicit ID exactly or an authored name case-insensitively."""
        if target_id is not None:
            target = self._by_id.get(target_id)
            if target is not None:
                return WikiLinkResolution(WikiLinkStatus.RESOLVED, target, 1)
            return WikiLinkResolution(WikiLinkStatus.MISSING)

        matches = self._by_name.get(name.casefold() if name is not None else "", {})
        if len(matches) == 1:
            return WikiLinkResolution(
                WikiLinkStatus.RESOLVED, next(iter(matches.values())), 1
            )
        if matches:
            return WikiLinkResolution(
                WikiLinkStatus.AMBIGUOUS, match_count=len(matches)
            )
        return WikiLinkResolution(WikiLinkStatus.MISSING)

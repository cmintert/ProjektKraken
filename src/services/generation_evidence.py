"""Request-local ranking of eligible facts without modifying saved data."""

import re
from collections.abc import Callable
from dataclasses import asdict, fields, replace
from typing import Any

from src.core.ai_generation import GenerationRequest
from src.core.authoring_context import (
    ContextRelation,
    EntityAuthoringContext,
    EventAuthoringContext,
)
from src.core.generation_budget import EvidenceBudget
from src.core.generation_grounding import GroundingPolicy
from src.core.generation_quality import estimate_tokens


def desktop_request(
    request: GenerationRequest, provider: str = "lmstudio"
) -> GenerationRequest:
    """Defer window discovery to the worker for local desktop prompts only."""
    if provider != "lmstudio" or not request.prompt_sections:
        return request
    return replace(request, grounding_variant="auto")


def qualify_ended(r: ContextRelation, day: float) -> ContextRelation:
    """Distinguish a known interval end from unresolved or absent evidence."""
    if (
        r.temporal_status == "inactive"
        and r.temporal_kind == "interval"
        and r.valid_to is not None
        and r.valid_to <= day
    ):
        return replace(
            r, temporal_summary="Ended by the viewing date. " + r.temporal_summary
        )
    return r


def normalize(text: str) -> str:
    """Normalize task and field separators without substring matching."""
    return " ".join(text.casefold().replace("_", " ").split())


class GenerationEvidenceSelector:
    """Rank evidence only after temporal qualification."""

    def __init__(self, policy: GroundingPolicy, task: str, root: str) -> None:
        """Start a fresh selection scope for one preparation."""
        self.policy = policy
        self.budget: EvidenceBudget | None = None
        self.dropped: set[str] = set()
        self.task = normalize(task)
        self.root = root
        self.labels: dict[str, dict[str, str]] = {}
        self.seen: set[str] = set()
        self._facts: set[tuple[Any, ...]] = set()
        self.duplicates = 0
        self.excluded = 0
        self.retained = 0
        self.omitted = 0

    def matches(self, value: str) -> bool:
        """Match whole terms, including multiword names."""
        term = normalize(value)
        return bool(
            term and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", self.task)
        )

    def rank(self, item: Any) -> int:
        """Prefer explicit matches, then direct, supporting and connected facts."""
        if isinstance(item, ContextRelation):
            vocabulary = self.labels.get(item.rel_type, {})
            terms = [
                item.rel_type,
                vocabulary.get("forward_label", ""),
                vocabulary.get("reverse_label", ""),
            ]
            terms.extend(
                x.name for x in (item.source, item.target) if x.id != self.root
            )
            if any(self.matches(t) for t in terms):
                return 0
            return (
                3
                if item.hop
                else 2
                if item.temporal_status in {"possible", "indeterminate"}
                else 1
            )
        event = getattr(item, "event", item)
        if self.matches(getattr(event, "name", "")):
            return 0
        return 2 if hasattr(event, "lore_date") else 1

    def eviction(
        self, sections: tuple[tuple[str, Any, bool], ...]
    ) -> tuple[str, int] | None:
        """Evict the lowest priority fact, preserving section tie breakers."""
        choice = None
        lowest = -1
        for key, items, oldest in sections:
            indices = range(len(items)) if oldest else reversed(range(len(items)))
            for index in indices:
                priority = self.rank(items[index])
                if priority > lowest:
                    choice = (key, index)
                    lowest = priority
        return choice

    def unique(self, items: list[Any]) -> list[Any]:
        """Deduplicate canonical relationships within this projection."""
        kept = []
        for item in items:
            if isinstance(item, ContextRelation) and item.id:
                key = (
                    item.id,
                    item.source.id,
                    item.target.id,
                    item.rel_type,
                    item.valid_from,
                    item.valid_to,
                    item.temporal_kind,
                    item.temporal_status,
                    repr(item.temporal_evidence),
                )
                if key in self._facts:
                    self.duplicates += 1
                    continue
                self._facts.add(key)
            kept.append(item)
        return kept

    def passages(
        self,
        lexical: list[dict[str, Any]],
        semantic: list[dict[str, Any]],
        limit: int,
        threshold: float,
    ) -> list[dict[str, Any]]:
        """Keep distinct source passages even when they share an object."""
        seen = set()
        hits: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        for label, rows in (("Direct Mention", lexical), ("Semantic", semantic)):
            for row in rows:
                if label == "Semantic" and row.get("score", 0.0) < threshold:
                    continue
                key = (
                    row.get("object_type"),
                    row.get("object_id"),
                    row.get("text_content", ""),
                )
                if not all(isinstance(part, str) and part for part in key[:2]):
                    continue
                if key in seen:
                    self.duplicates += 1
                    continue
                seen.add(key)
                (hits if label == "Direct Mention" else candidates).append(
                    {**row, "_match_type": label}
                )
        if len(candidates) > limit:
            candidates.sort(key=lambda hit: not self.matches(hit.get("name") or ""))
        retained = hits + candidates[: max(0, limit)]
        self.retained += len(retained)
        self.omitted += len(hits) + len(candidates) - len(retained)
        return retained

    def fit[T: (EntityAuthoringContext, EventAuthoringContext)](
        self, context: T, render: Callable[[T], str]
    ) -> T | None:
        """Fit whole ranked records, keeping timing notices and source evidence intact."""
        if not self.budget or estimate_tokens(render(context)) <= self.budget.authoring:
            return context
        self.dropped.add("authoring")
        groups = {
            field.name: getattr(context, field.name)
            for field in fields(context)
            if field.name not in {"omitted_counts", "temporal_notices"}
            and isinstance(getattr(context, field.name), tuple)
        }
        order = sorted(
            (
                (key, index)
                for key, items in groups.items()
                for index in range(len(items))
            ),
            key=lambda pair: self.rank(groups[pair[0]][pair[1]]),
        )

        def subset(count: int) -> T:
            keep = set(order[:count])
            changes: dict[str, Any] = {}
            omitted = dict(context.omitted_counts)
            for key, items in groups.items():
                retained = tuple(
                    item for i, item in enumerate(items) if (key, i) in keep
                )
                if len(retained) < len(items):
                    changes[key] = retained
                    omitted[key] = omitted.get(key, 0) + len(items) - len(retained)
            return replace(
                context, **changes, omitted_counts=tuple(sorted(omitted.items()))
            )

        low, high = 0, len(order)
        best = None
        while low <= high:
            mid = (low + high) // 2
            candidate = subset(mid)
            if estimate_tokens(render(candidate)) <= self.budget.authoring:
                best = candidate
                low = mid + 1
            else:
                high = mid - 1
        if best is None:
            self.omitted += len(order) + sum(dict(context.omitted_counts).values())
        return best

    def observe(self, context: Any) -> None:
        """Record bounded evidence and seed authoritative relation identities."""
        facts = context.to_dict()
        self.retained = sum(
            len(v)
            for k, v in facts.items()
            if isinstance(v, list) and k != "omitted_counts"
        )
        self.omitted = sum(
            n for k, n in context.omitted_counts if not k.endswith("_details")
        )
        self.seen = {
            r.id
            for key in (
                "direct_relations",
                "neighborhood_relations",
                "temporal_history",
                "linked_references",
            )
            for r in getattr(context, key, ())
            if r.id
        }

    def diagnostics(self, sections: tuple[tuple[str, str], ...]) -> dict[str, Any]:
        """Return counts and approximate costs without copying world content."""
        return dict(
            variant=self.policy.variant,
            **(
                {
                    "budget": asdict(self.budget),
                    "limited_sections": sorted(self.dropped),
                }
                if self.budget
                else {}
            ),
            eligible=self.retained + self.omitted + self.duplicates,
            retained=self.retained,
            duplicates=self.duplicates,
            policy_exclusions=self.excluded,
            budget_omissions=self.omitted,
            estimated_tokens={k: estimate_tokens(v) for k, v in sections},
        )

"""Independent, opt-in generation experiments."""

from dataclasses import dataclass
from types import MappingProxyType

RULES = MappingProxyType(
    {
        "create": "Describe only supplied facts. Keep sparse material concise.",
        "revise": "Improve clarity while preserving names, structure, facts and meaning.",
        "condense": "Remove secondary detail without adding claims or changing meaning.",
        "expand_grounded": "Elaborate on supplied details without adding canon.",
        "expand_creative": "Offer consistent inventions as proposals, distinct from saved facts.",
        "custom": "Follow the author's task and voice. Separate requested invention from facts.",
    }
)


@dataclass(frozen=True)
class GroundingPolicy:
    """Resolve the independent switches for one frozen request."""

    variant: str = "A"

    def __post_init__(self) -> None:
        """Reject unknown variants before resolving any evidence."""
        if self.variant not in tuple("ABCDEFG"):
            raise ValueError("Unknown grounding variant")

    @property
    def typed(self) -> bool:
        """Include saved classifications and explicit chronology."""
        return self.variant in ("C", "E", "F", "G")

    @property
    def select(self) -> bool:
        """Use relevance ranking and identity deduplication."""
        return self.variant in ("D", "E", "F", "G")

    @property
    def expanded(self) -> bool:
        """Use a supplied active context window for the larger evidence profiles."""
        return self.variant in ("F", "G")

    def instructions(self, operation: str) -> str:
        """Keep the author persona and date rule outside the factual policy."""
        if self.variant not in ("B", "E", "F", "G"):
            return ""
        return (
            "Respect supplied identities, types, relationship direction and timing. "
            "Missing evidence means unknown. Preserve uncertainty. Never infer titles, ownership, ancestry, motives or causes. "
            "Preserve source Markdown and [[Wiki Links]]. "
            + RULES.get(operation, RULES["custom"])
            + (
                " Use explicit evidence to answer directly. Parentheses after names give saved classifications. "
                "An ended interval is known history. For a point event overlapping a longer event, the point occurs during it. "
                "Read before and after from the named events' perspective. Preserve any stated uncertainty."
                if self.variant == "G"
                else ""
            )
        )

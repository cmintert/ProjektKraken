"""Estimate optional evidence capacity after protecting authored input and output."""

from dataclasses import dataclass

from src.core.generation_prompt import EVIDENCE_MARKERS, PromptSections
from src.core.generation_quality import estimate_tokens

MIN_VALIDATED_WINDOW = 8192
MAX_AUTO_OUTPUT = 8192
MIN_AUTO_OUTPUT = 2048
INSTRUCTION_LIMIT = 512
LIMITS = {"authoring": 8192, "retrieved": 4096, "spatial": 2048}


class ContextBudgetError(ValueError):
    """The authored prompt cannot fit the requested model window."""


def expanded_output(output: int, mode: str) -> int:
    """Respect manual limits and bound the experimental automatic allowance."""
    return (
        min(MAX_AUTO_OUTPUT, max(MIN_AUTO_OUTPUT, output)) if mode == "auto" else output
    )


def reserve(window: int) -> int:
    """Leave room for chat framing and tokenizer variation."""
    return max(512, window // 10)


def fits(window: int, prompt: dict[str, str], output: int) -> bool:
    """Check the final messages, including any trial overrides."""
    return (
        sum(map(estimate_tokens, prompt.values())) + output + reserve(window) <= window
    )


@dataclass(frozen=True)
class EvidenceBudget:
    """Section ceilings in estimated tokens for an expanded request."""

    window: int
    authoring: int
    retrieved: int
    spatial: int

    @classmethod
    def allocate(
        cls,
        window: int | None,
        system: str,
        instructions: str,
        sections: PromptSections,
        output: int,
    ) -> "EvidenceBudget":
        """Scale only enabled evidence sections and preserve the source verbatim."""
        if not window or window <= 0 or not sections:
            raise ContextBudgetError(
                "Expanded grounding requires a loaded model context window and prompt sections."
            )
        if estimate_tokens(instructions) > INSTRUCTION_LIMIT:
            raise ContextBudgetError(
                "Grounding instructions exceed the reserved allowance."
            )
        fixed = sum(
            estimate_tokens(value)
            for key, value in sections
            if key not in EVIDENCE_MARKERS
        )
        available = (
            window
            - reserve(window)
            - output
            - fixed
            - estimate_tokens(system)
            - INSTRUCTION_LIMIT
            - 32
        )
        if available < 0:
            raise ContextBudgetError(
                "Insufficient model context for the task, source and output allowance."
            )
        enabled = dict(sections)
        total = sum(v for k, v in LIMITS.items() if k in enabled)
        return cls(
            window,
            **{
                k: min(v, v * available // max(1, total)) if k in enabled else 0
                for k, v in LIMITS.items()
            },
        )

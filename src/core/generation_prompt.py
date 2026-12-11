"""Ordered prompt sections and evidence slots for description generation."""

from collections.abc import Mapping

type PromptSections = tuple[tuple[str, str], ...]

EVIDENCE_MARKERS = {
    "authoring": "{{AUTHORING_CONTEXT}}",
    "retrieved": "{{RAG_CONTEXT}}",
    "spatial": "{{SPATIAL_CONTEXT}}",
}


def resolve_sections(
    sections: PromptSections, evidence: Mapping[str, str]
) -> PromptSections:
    """Fill evidence slots by ID while retaining all other section bytes."""
    return tuple(
        (key, evidence.get(key, "") if key in EVIDENCE_MARKERS else text)
        for key, text in sections
    )


def render_sections(sections: PromptSections) -> str:
    """Serialize sections in order, preserving separators around empty slots."""
    return "\n\n".join(text for _, text in sections)

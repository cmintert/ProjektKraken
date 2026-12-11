"""Prompt Builder Service Module.

Encapsulates prompt construction, variable substitution, and context formatting
for LLM generation. Extracted from LLMGenerationWidget to enforce separation
of concerns between UI and business logic.
"""

import logging
import re
from typing import Any, Dict, List, Optional

from src.core.generation_prompt import (
    EVIDENCE_MARKERS,
    PromptSections,
    render_sections,
)

logger = logging.getLogger(__name__)

# Default system prompt used for LLM content generation.
# Defines the LLM's role, tone, and behavior for worldbuilding tasks.
# Used as a fallback when no custom persona is configured in QSettings
# (key: 'ai_gen_system_prompt', managed via Settings → AI Settings).
DEFAULT_SYSTEM_PROMPT = (
    "You are an expert fantasy world-builder assisting a user in creating a "
    "rich and immersive setting. Your tone is descriptive, evocative, and "
    "consistent with high-fantasy literature.\n\n"
    "CONTEXT: This world may provide timeline dates as factual reference data."
)

DESCRIPTION_DATE_POLICY = (
    "APPLICATION RULE: Return a timeless description with no explicit dates. "
    "Do not write calendar dates, years, named month/day dates, era-qualified "
    "years, or raw lore-date numbers. Preserve the stable fact by omitting the "
    "date or using relative chronology when needed."
)

_MAX_RETRIEVAL_QUERY_CHARS = 300
_MAX_RETRIEVAL_SUBJECT_CHARS = 100
_RETRIEVAL_VARIABLE = re.compile(r"\{(name|type|description|lore_date)\}")


def build_retrieval_query(task_template: str, context: Dict[str, Any]) -> str:
    """Build a bounded search query from the task and selected object only.

    The assembled generation prompt and authored description must never become
    implicit search input. The task comes first so its intent survives the
    retrieval service's own 300-character limit.
    """
    for placeholder in EVIDENCE_MARKERS.values():
        task_template = task_template.replace(placeholder, " ")
    variables = {
        "name": context.get("name", ""),
        "type": context.get("type", ""),
        "description": "the subject",
        "lore_date": context.get("lore_date", ""),
    }
    task = _RETRIEVAL_VARIABLE.sub(
        lambda match: str(variables[match[1]]), task_template
    )
    task_text = " ".join(task.split())
    object_type = str(context.get("object_type") or "").strip()
    name = str(context.get("name") or "").strip()
    object_id = str(context.get("object_id") or "").strip()
    subject_value = name or object_id
    subject = (
        "Subject: " + " ".join(part for part in (object_type, subject_value) if part)
        if subject_value
        else ""
    )[:_MAX_RETRIEVAL_SUBJECT_CHARS]
    task_budget = _MAX_RETRIEVAL_QUERY_CHARS - len(subject) - bool(subject)
    bounded_task = task_text[:task_budget].rstrip()
    return "\n".join(part for part in (bounded_task, subject) if part)


class PromptBuilder:
    """Builds structured prompts for LLM generation.

    Encapsulates prompt assembly, variable substitution, and context
    formatting logic. Produces a dict with 'system' and 'user' keys
    suitable for chat-based LLM APIs.
    """

    def __init__(self, system_prompt: Optional[str] = None) -> None:
        """Initialize PromptBuilder.

        Args:
            system_prompt: Custom system prompt / persona. Falls back to
                DEFAULT_SYSTEM_PROMPT if not provided.

        """
        persona = system_prompt or DEFAULT_SYSTEM_PROMPT
        self.system_prompt = f"{persona.rstrip()}\n\n{DESCRIPTION_DATE_POLICY}"

    def build_context_string(self, context: Dict[str, Any]) -> str:
        """Build a formatted context string from editor context data.

        Args:
            context: Context dictionary from the editor, typically
                containing keys like 'name', 'type', 'lore_date',
                'existing_description'.

        Returns:
            str: Newline-separated context lines.

        """
        context_lines: List[str] = []

        if "name" in context:
            context_lines.append(f"Name: {context['name']}")
        if "type" in context:
            context_lines.append(f"Type: {context['type']}")
        if "lore_date" in context:
            context_lines.append(f"Lore Date: {context['lore_date']}")
        if "existing_description" in context:
            label = (
                "Author's draft (not established World Context)"
                if context.get("object_type") == "entity"
                and context.get("entity_context_mode")
                else "Description"
            )
            context_lines.append(f"{label}: {context['existing_description']}")

        # Add any additional context fields not already handled
        known_keys = {
            "name",
            "type",
            "lore_date",
            "existing_description",
            "description",
            # Metadata keys consumed by spatial-context lookup — not LLM-facing.
            "object_id",
            "object_type",
            "authoring_date",
        }
        context_lines.extend(
            f"{k.replace('_', ' ').title()}: {v}"
            for k, v in context.items()
            if k not in known_keys
        )

        return "\n".join(context_lines)

    def substitute_variables(self, user_prompt: str, context: Dict[str, Any]) -> str:
        """Substitute variables like {name} in the user prompt.

        Args:
            user_prompt: Raw user instruction with variable placeholders.
            context: Context dictionary from editor.

        Returns:
            str: Prompt with variables replaced by context values.

        """
        subst_context = {
            "name": context.get("name", ""),
            "type": context.get("type", ""),
            "description": context.get("existing_description", ""),
            "lore_date": context.get("lore_date", ""),
        }

        result = user_prompt
        for key, val in subst_context.items():
            result = result.replace(f"{{{key}}}", str(val))

        return result

    def construct_prompt(
        self,
        context_str: str,
        user_prompt: str,
        include_rag_placeholder: bool = False,
        include_spatial_placeholder: bool = False,
        include_authoring_placeholder: bool = False,
        object_type: str | None = None,
    ) -> Dict[str, str]:
        """Construct the final structured prompt with persona and context.

        Uses the ordering: Data blocks BEFORE Task instruction. This reduces
        recency bias — the LLM reads the data first, then receives the
        creative task as the final instruction it must follow.

        Args:
            context_str: Formatted context string with entity/event details.
            user_prompt: User's custom prompt/task (already substituted).
            include_rag_placeholder: Whether to include the {{RAG_CONTEXT}}
                placeholder for later injection by the worker.
            include_spatial_placeholder: Whether to include the
                {{SPATIAL_CONTEXT}} placeholder for later injection by the
                worker.
            include_authoring_placeholder: Whether to include the deterministic
                {{AUTHORING_CONTEXT}} placeholder for Event generation.
            object_type: Context object type. ``entity`` and ``event`` receive
                matching prompt headings; other values use ``Item``.

        Returns:
            Dict[str, str]: Structured prompt with 'system' and 'user' keys.

        """
        sections = self.construct_sections(
            context_str,
            user_prompt,
            include_rag_placeholder=include_rag_placeholder,
            include_spatial_placeholder=include_spatial_placeholder,
            include_authoring_placeholder=include_authoring_placeholder,
            object_type=object_type,
        )
        return self.render_prompt(sections)

    def construct_sections(
        self,
        context_str: str,
        user_prompt: str,
        *,
        include_rag_placeholder: bool = False,
        include_spatial_placeholder: bool = False,
        include_authoring_placeholder: bool = False,
        object_type: str | None = None,
    ) -> PromptSections:
        """Assemble data and evidence slots before the final task."""
        sections: list[tuple[str, str]] = []

        # -- DATA: ENTITY/EVENT DETAILS -- (placed first)
        if context_str:
            context_label = {
                "entity": "Entity",
                "event": "Event",
            }.get((object_type or "").lower(), "Item")
            sections.append(("subject", f"[{context_label}]\n{context_str}"))

        # -- DATA: AUTHORITATIVE CONTEXT -- (optional placeholder)
        if include_authoring_placeholder:
            sections.append(("authoring", EVIDENCE_MARKERS["authoring"]))

        # -- DATA: RAG CONTEXT -- (optional placeholder)
        if include_rag_placeholder:
            sections.append(("retrieved", EVIDENCE_MARKERS["retrieved"]))

        # -- DATA: SPATIAL CONTEXT -- (optional placeholder)
        if include_spatial_placeholder:
            sections.append(("spatial", EVIDENCE_MARKERS["spatial"]))

        # -- TASK -- (placed last to reduce recency bias)
        sections.append(("task", f"[Task]\n{user_prompt}"))
        return tuple(sections)

    def render_prompt(self, sections: PromptSections) -> dict[str, str]:
        """Render the chat provider's system and user messages."""
        return {"system": self.system_prompt, "user": render_sections(sections)}

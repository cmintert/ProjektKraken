"""Serializable contracts for AI-assisted description generation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from src.core.generation_prompt import PromptSections

AI_GENERATION_PREFERENCES_VERSION = 3


class TaskIntent(str, Enum):
    """Authoring purpose of a task template."""

    CREATE = "create"
    UPDATE = "update"
    GENERAL = "general"


class TaskTemplateSource(str, Enum):
    """Ownership and mutability of a task template."""

    BUILT_IN = "built_in"
    WORLD = "world"


@dataclass(frozen=True)
class TaskTemplate:
    """Serializable task prompt available to description-generation widgets."""

    template_id: str
    name: str
    description: str
    intent: TaskIntent
    content: str
    source: TaskTemplateSource = TaskTemplateSource.WORLD
    operation: str = "custom"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskTemplate":
        """Build a template from a portable preferences snapshot."""
        intent_value = str(data.get("intent", TaskIntent.GENERAL.value))
        source_value = str(data.get("source", TaskTemplateSource.WORLD.value))
        try:
            intent = TaskIntent(intent_value)
        except ValueError:
            intent = TaskIntent.GENERAL
        try:
            source = TaskTemplateSource(source_value)
        except ValueError:
            source = TaskTemplateSource.WORLD
        return cls(
            template_id=str(data.get("template_id", "")),
            name=str(data.get("name", "")),
            description=str(data.get("description", "")),
            intent=intent,
            content=str(data.get("content", "")),
            source=source,
            operation=str(data.get("operation", "custom")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable template snapshot."""
        return {
            "template_id": self.template_id,
            "name": self.name,
            "description": self.description,
            "intent": self.intent.value,
            "content": self.content,
            "source": self.source.value,
            "operation": self.operation,
        }


class GenerationApplyMode(str, Enum):
    """How an approved generation should be applied to an editor."""

    REPLACE = "replace"
    APPEND = "append"
    DISCARD = "discard"


@dataclass(frozen=True)
class PreparedGeneration:
    """Exact prepared provider messages and their disclosed source blocks."""

    prompt: dict[str, str]
    authoring_context: str | None = None
    rag_context: str | None = None
    spatial_context: str | None = None
    description_date_values: tuple[float, ...] = ()
    source_references: tuple[tuple[str, str], ...] = ()
    context_warnings: tuple[str, ...] = ()
    prompt_sections: PromptSections = ()
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PreparedGeneration":
        """Restore a detached preparation snapshot on the receiving thread."""
        prompt = data["prompt"]
        if not isinstance(prompt, dict) or not all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in prompt.items()
        ):
            raise ValueError("Prepared prompt must contain text messages")
        return cls(
            dict(prompt),
            data.get("authoring_context"),
            data.get("rag_context"),
            data.get("spatial_context"),
            tuple(float(value) for value in data.get("description_date_values", [])),
            tuple(tuple(item) for item in data.get("source_references", [])),
            tuple(str(item) for item in data.get("context_warnings", [])),
            tuple((key, text) for key, text in data.get("prompt_sections", ())),
            deepcopy(data.get("diagnostics", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a detached snapshot safe for queued delivery."""
        return {
            "prompt": dict(self.prompt),
            "authoring_context": self.authoring_context,
            "rag_context": self.rag_context,
            "spatial_context": self.spatial_context,
            "description_date_values": list(self.description_date_values),
            "source_references": list(self.source_references),
            "context_warnings": list(self.context_warnings),
            "prompt_sections": self.prompt_sections,
            "diagnostics": deepcopy(self.diagnostics),
        }


@dataclass(frozen=True)
class GenerationRequest:
    """Serializable input contract for one description-generation task."""

    prompt: dict[str, str]
    max_tokens: int = 512
    temperature: float = 0.7
    db_path: str | None = None
    rag_limit: int = 3
    retrieval_query: str = ""
    exclude_names: tuple[str, ...] = ()
    target_id: str | None = None
    source_hash: str | None = None
    object_type: str | None = None
    active_map_id: str | None = None
    playhead_date: float | None = None
    spatial_enabled: bool = False
    rag_enabled: bool = True
    authoring_context_enabled: bool = False
    authoring_date: float | None = None
    entity_context_mode: str = "all_history"
    include_undated: bool = True
    operation: str = "custom"
    budget_mode: str = "manual"
    prepared: PreparedGeneration | None = None
    prompt_sections: PromptSections = ()
    grounding_variant: str = "A"
    model_context_window: int | None = None
    authoring_timing: str = ""
    include_maps: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Return a serialization-safe snapshot for queued boundaries."""
        return {
            "include_maps": self.include_maps,
            "prompt": dict(self.prompt),
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "db_path": self.db_path,
            "rag_limit": self.rag_limit,
            "retrieval_query": self.retrieval_query,
            "exclude_names": list(self.exclude_names),
            "target_id": self.target_id,
            "source_hash": self.source_hash,
            "object_type": self.object_type,
            "active_map_id": self.active_map_id,
            "playhead_date": self.playhead_date,
            "spatial_enabled": self.spatial_enabled,
            "rag_enabled": self.rag_enabled,
            "authoring_context_enabled": self.authoring_context_enabled,
            "authoring_date": self.authoring_date,
            "authoring_timing": self.authoring_timing,
            "entity_context_mode": self.entity_context_mode,
            "include_undated": self.include_undated,
            "operation": self.operation,
            "budget_mode": self.budget_mode,
            "grounding_variant": self.grounding_variant,
            "model_context_window": self.model_context_window,
            "prepared": self.prepared.to_dict() if self.prepared is not None else None,
            "prompt_sections": self.prompt_sections,
        }


@dataclass(frozen=True)
class ModelReply:
    """A provider-neutral model reply which preserves the API response shape.

    ``content`` is the exact user-visible text returned by the model. Reasoning,
    tool calls, and completion metadata are kept separate so they cannot leak
    into an entity or event description.
    """

    content: str
    reasoning_content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    model: str = ""
    system_fingerprint: str | None = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_provider_result(cls, result: dict[str, Any]) -> "ModelReply":
        """Create a reply from the provider dictionary contract."""
        text = result.get("text", "")
        reasoning = result.get("reasoning_content", "")
        return cls(
            content=text if isinstance(text, str) else str(text),
            reasoning_content=(
                reasoning if isinstance(reasoning, str) else str(reasoning)
            ),
            tool_calls=list(result.get("tool_calls") or []),
            finish_reason=result.get("finish_reason"),
            usage=dict(result.get("usage") or {}),
            model=str(result.get("model") or ""),
            system_fingerprint=result.get("system_fingerprint"),
            provider_metadata=dict(result.get("provider_metadata") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable representation."""
        return {
            "content": self.content,
            "reasoning_content": self.reasoning_content,
            "tool_calls": self.tool_calls,
            "finish_reason": self.finish_reason,
            "usage": self.usage,
            "model": self.model,
            "system_fingerprint": self.system_fingerprint,
            "provider_metadata": self.provider_metadata,
        }


@dataclass(frozen=True)
class GenerationReviewResult:
    """The user's reviewed text and explicit editor action."""

    action: GenerationApplyMode
    text: str
    rating: int = 0
    comment: str = ""
    target_id: str | None = None
    source_hash: str | None = None
    reply: ModelReply | None = None


@dataclass(frozen=True)
class AIGenerationPreferences:
    """Portable, versioned creative preferences stored inside a world."""

    version: int = AI_GENERATION_PREFERENCES_VERSION
    persona: str = ""
    max_tokens: int = 512
    budget_mode: str = "auto"
    operation: str = "custom"
    include_undated: bool = False
    temperature_percent: int = 70
    rag_enabled: bool = True
    rag_limit: int = 3
    spatial_enabled: bool = False
    filter_reasoning: bool = True
    audit_enabled: bool = False
    selected_entity_template_id: str = ""
    selected_event_template_id: str = ""
    entity_prompt_draft: str = ""
    event_prompt_draft: str = ""
    custom_task_templates: tuple[TaskTemplate, ...] = ()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AIGenerationPreferences":
        """Load known fields while tolerating newer schema versions."""
        legacy_id = str(data.get("selected_template_id", ""))
        legacy_map = {
            "description_default": "create_complete_description",
            "description_detailed": "expand_grounded_detail",
            "description_concise": "condense_essential_version",
            "fantasy_worldbuilder": "",
        }
        migrated_id = legacy_map.get(legacy_id, legacy_id)
        raw_templates = data.get("custom_task_templates", [])
        templates = tuple(
            template
            for raw in raw_templates
            if isinstance(raw, dict)
            and (template := TaskTemplate.from_dict(raw)).template_id
            and template.source == TaskTemplateSource.WORLD
        )
        return cls(
            version=int(data.get("version", 1)),
            persona=str(data.get("persona", "")),
            max_tokens=int(data.get("max_tokens", 512)),
            budget_mode=str(
                data.get("budget_mode", "manual" if "max_tokens" in data else "auto")
            ),
            operation=str(data.get("operation", "custom")),
            include_undated=bool(data.get("include_undated", False)),
            temperature_percent=int(data.get("temperature_percent", 70)),
            rag_enabled=bool(data.get("rag_enabled", True)),
            rag_limit=int(data.get("rag_limit", 3)),
            spatial_enabled=bool(data.get("spatial_enabled", False)),
            filter_reasoning=bool(data.get("filter_reasoning", True)),
            audit_enabled=bool(data.get("audit_enabled", False)),
            selected_entity_template_id=str(
                data.get("selected_entity_template_id", migrated_id)
            ),
            selected_event_template_id=str(
                data.get("selected_event_template_id", migrated_id)
            ),
            entity_prompt_draft=str(data.get("entity_prompt_draft", "")),
            event_prompt_draft=str(data.get("event_prompt_draft", "")),
            custom_task_templates=templates,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""
        return {
            "version": self.version,
            "persona": self.persona,
            "max_tokens": self.max_tokens,
            "budget_mode": self.budget_mode,
            "operation": self.operation,
            "include_undated": self.include_undated,
            "temperature_percent": self.temperature_percent,
            "rag_enabled": self.rag_enabled,
            "rag_limit": self.rag_limit,
            "spatial_enabled": self.spatial_enabled,
            "filter_reasoning": self.filter_reasoning,
            "audit_enabled": self.audit_enabled,
            "selected_entity_template_id": self.selected_entity_template_id,
            "selected_event_template_id": self.selected_event_template_id,
            "entity_prompt_draft": self.entity_prompt_draft,
            "event_prompt_draft": self.event_prompt_draft,
            "custom_task_templates": [
                template.to_dict() for template in self.custom_task_templates
            ],
        }


def apply_reviewed_generation(
    current_text: str,
    result: GenerationReviewResult,
) -> str:
    """Apply an explicit review action without parsing control text."""
    if result.action == GenerationApplyMode.REPLACE:
        return result.text
    if result.action == GenerationApplyMode.APPEND:
        return f"{current_text}\n\n{result.text}" if current_text else result.text
    return current_text

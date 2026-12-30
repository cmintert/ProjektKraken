"""Shared background preparation and inference for desktop and MCP generation."""

import asyncio
import logging
from collections.abc import Callable
from typing import Any, Optional

from PySide6.QtCore import QThread, Signal

from src.core.ai_generation import GenerationRequest, ModelReply, PreparedGeneration
from src.core.authoring_context import EntityAuthoringContext
from src.core.entity_context_mode import EntityContextMode
from src.core.generation_budget import (
    MAX_AUTO_OUTPUT,
    MIN_VALIDATED_WINDOW,
    ContextBudgetError,
    EvidenceBudget,
    expanded_output,
    fits,
)
from src.core.generation_grounding import GroundingPolicy
from src.core.generation_prompt import (
    EVIDENCE_MARKERS,
    render_sections,
    resolve_sections,
)
from src.core.generation_quality import estimate_tokens
from src.core.operation_trace import safe_stack
from src.services.authoring_context_builder import (
    format_entity_authoring_context,
    format_event_authoring_context,
    lookup_entity_authoring_context,
    lookup_event_authoring_context,
)
from src.services.generation_context_policy import select_entity_evidence
from src.services.generation_evidence import GenerationEvidenceSelector
from src.services.llm_provider import get_provider_settings_from_qsettings
from src.services.lmstudio_config import active_context_window
from src.services.prompt_builder import DESCRIPTION_DATE_POLICY
from src.services.rag_service import RAGService, retrieval_exclusion_kwargs
from src.services.spatial_context_builder import lookup_spatial_context

logger = logging.getLogger(__name__)
GenerationPrompt = str | dict[str, str]


def _normalize_generation_prompt(prompt: object) -> GenerationPrompt:
    """Validate and copy a prompt crossing into the generation worker.

    Args:
        prompt: Legacy string prompt or structured prompt object.

    Returns:
        A string prompt or a detached ``system``/``user`` prompt dictionary.

    Raises:
        TypeError: If the prompt does not match the supported contract.

    """
    if isinstance(prompt, str):
        return prompt
    if not isinstance(prompt, dict):
        raise TypeError("Generation prompt must be a string or dictionary")

    system_prompt = prompt.get("system", "")
    user_prompt = prompt.get("user")
    if not isinstance(system_prompt, str) or not isinstance(user_prompt, str):
        raise TypeError(
            "Structured generation prompts require string 'system' and 'user' values"
        )
    return {"system": system_prompt, "user": user_prompt}


class GenerationWorker(QThread):
    """Worker thread for LLM text generation.

    Runs generation in background to avoid blocking the UI.
    """

    # chunk_received = Signal(str)  # Removed as per user request
    context_prepared = Signal(object)
    generation_complete = Signal(object)  # ModelReply
    generation_error = Signal(str)  # Error message

    def __init__(
        self,
        provider: Any,
        prompt: GenerationPrompt,
        max_tokens: int,
        temperature: float,
        db_path: Optional[str] = None,
        rag_limit: int = 3,
        exclude_names: Optional[list[str]] = None,
        object_id: Optional[str] = None,
        object_type: Optional[str] = None,
        active_map_id: Optional[str] = None,
        spatial_enabled: bool = False,
        request: GenerationRequest | None = None,
        preview_only: bool = False,
        rag_factory: Callable[[str], RAGService] | None = None,
    ) -> None:
        """Initialize generation worker.

        Args:
            provider: LLM provider instance.
            prompt: Text prompt (str) or structured prompt (dict with
                'system' and 'user' keys) for generation.
            max_tokens: Maximum tokens to generate.
            temperature: Temperature parameter (0.0-2.0).
            db_path: Optional path to database for RAG context.
            rag_limit: Number of RAG items to retrieve.
            exclude_names: Entity/event names to exclude from RAG hits.
            object_id: UUID of the entity/event being generated for. Required
                together with ``active_map_id`` for spatial context.
            object_type: ``"entity"`` or ``"event"``.
            active_map_id: ID of the map currently selected in the map widget,
                used as the strict primary map for spatial context lookup.
            spatial_enabled: When True, the worker attempts to inject a
                ``[Spatial Context]`` block in place of ``{{SPATIAL_CONTEXT}}``.

        """
        super().__init__()
        self.preview_only = preview_only
        self.rag_factory = rag_factory
        self.prepared = request.prepared if request else None
        self.entity_context_mode = (
            request.entity_context_mode if request else "all_history"
        )
        self.include_undated = request.include_undated if request else True
        self.include_maps = request.include_maps if request else True
        self.provider = provider
        raw_prompt: object = request.prompt if request is not None else prompt
        self.prompt = _normalize_generation_prompt(raw_prompt)
        self._prompt_sections = tuple(request.prompt_sections) if request else ()
        self._automatic = bool(request and request.grounding_variant == "auto")
        self._operation = request.operation if request else "custom"
        self._budget_mode = request.budget_mode if request else "manual"
        self._configure_policy(
            GroundingPolicy(
                "A" if not request or self._automatic else request.grounding_variant
            ),
            request.target_id or "" if request else "",
        )
        self._window = request.model_context_window if request else None
        self._evidence: dict[str, str] = {}
        if request is not None:
            self.max_tokens = request.max_tokens
            self.temperature = request.temperature
            self.db_path = request.db_path
            self.rag_limit = request.rag_limit
            self.retrieval_query = request.retrieval_query
            self.exclude_names = list(request.exclude_names)
            self.object_id = request.target_id
            self.object_type = request.object_type
            self.active_map_id = request.active_map_id
            self.playhead_date = request.playhead_date
            self.spatial_enabled = request.spatial_enabled
            self.rag_enabled = request.rag_enabled
            self.authoring_context_enabled = request.authoring_context_enabled
            self.authoring_date = request.authoring_date
            self.authoring_timing = request.authoring_timing
        else:
            self.max_tokens = max_tokens
            self.temperature = temperature
            self.db_path = db_path
            self.rag_limit = rag_limit
            self.retrieval_query = ""
            self.exclude_names = exclude_names or []
            self.object_id = object_id
            self.object_type = object_type
            self.active_map_id = active_map_id
            self.playhead_date = None
            self.spatial_enabled = spatial_enabled
            self.rag_enabled = db_path is not None
            self.authoring_context_enabled = False
            self.authoring_date = None
            self.authoring_timing = ""
        # Populated during run() when spatial context is actually injected;
        # read by the widget to drive the post-generation transparency label.
        self.rag_context_used: Optional[str] = None
        self.spatial_context_used: Optional[str] = None
        self.authoring_context_used: Optional[str] = None
        self.description_date_values: tuple[float, ...] = ()
        self.source_references: tuple[tuple[str, str], ...] = ()
        self.context_warnings: list[str] = []
        self._cancelled = False

    def _user_message(self) -> str:
        return self.prompt if isinstance(self.prompt, str) else self.prompt["user"]

    def _set_user_message(self, user_message: str) -> None:
        if isinstance(self.prompt, str):
            self.prompt = user_message
        else:
            self.prompt["user"] = user_message

    def _has_evidence_slot(self, key: str) -> bool:
        if self._prompt_sections:
            return any(section == key for section, _ in self._prompt_sections)
        return EVIDENCE_MARKERS[key] in self._user_message()

    def _fill_evidence_slot(self, key: str, text: str) -> None:
        if self._prompt_sections:
            self._evidence[key] = text
        else:
            self._set_user_message(
                self._user_message().replace(EVIDENCE_MARKERS[key], text)
            )

    def _apply_rag_to_prompt(self) -> None:
        """Resolve retrieval and fill its slot or apply the legacy fallback."""
        # Check if RAG is useful/enabled
        dated = self.object_type == "event" or self.entity_context_mode != "all_history"
        if dated and not self.include_undated:
            self.context_warnings.append(
                "Undated retrieved prose excluded at the selected date."
            )
            if self._prompt_sections or isinstance(self.prompt, dict):
                self._fill_evidence_slot("retrieved", "")
            return
        if not self.rag_enabled or not self.db_path:
            return
        has_slot = self._has_evidence_slot("retrieved")
        if self._prompt_sections and not has_slot:
            return
        query = self.retrieval_query
        if not query:
            if self._prompt_sections:
                return
            query = self._user_message()
        rag_context = self._retrieve_context(self.db_path, query)
        if dated and rag_context:
            self.context_warnings.append(
                "Dated retrieval excludes appended relationships."
            )
        if has_slot:
            self._fill_evidence_slot(
                "retrieved",
                f"[Retrieved Context]\n{rag_context}" if rag_context else "",
            )
        elif rag_context:
            self._set_user_message(
                f"[Context]\n{rag_context}\n\n{self._user_message()}"
            )
        self.rag_context_used = rag_context or None

    def _retrieve_context(self, db_path: str, query: str) -> str:
        if self.rag_limit <= 0:
            return ""
        try:
            rag_service = (
                self.rag_factory(db_path) if self.rag_factory else RAGService(db_path)
            )
            if self.selector.policy.select or self.selector.policy.typed:
                rag_service.selector = self.selector
            logger.info(
                "RAG: Searching context (query_chars=%d limit=%d)",
                len(query),
                self.rag_limit,
            )
            options = retrieval_exclusion_kwargs(
                self.object_type, self.object_id, self.exclude_names
            )
            if self.object_type == "event" or self.entity_context_mode != "all_history":
                options["enrichment"] = "none"
            context = rag_service.get_context(query, top_k=self.rag_limit, **options)
            self.source_references = getattr(rag_service, "source_references", ())
            retrieval_error = getattr(rag_service, "last_error", None)
            if isinstance(retrieval_error, str):
                self.context_warnings.append(retrieval_error)
            logger.info("RAG: Retrieved context (chars=%d)", len(context or ""))
            return context or ""
        except Exception as error:
            logger.error(
                "RAG service failure error_type=%s stack=%s",
                type(error).__name__,
                safe_stack(error),
            )
            return ""

    def _lookup_entity_context(self) -> EntityAuthoringContext | None:
        assert self.db_path is not None and self.object_id is not None
        if self.entity_context_mode == "all_history":
            return lookup_entity_authoring_context(
                self.db_path,
                self.object_id,
                generation_include_undated=True,
                **self._selection,
            )
        return lookup_entity_authoring_context(
            self.db_path,
            self.object_id,
            mode=EntityContextMode(self.entity_context_mode),
            generation_include_undated=self.include_undated,
            **self._selection,
            context_date=self.authoring_date,
        )

    def _apply_authoring_context_to_prompt(self) -> None:
        """Inject deterministic authoring context using a read-only connection."""
        if not self._has_evidence_slot("authoring"):
            return

        context_text: Optional[str] = None
        if (
            self.authoring_context_enabled
            and self.object_type == "entity"
            and self.entity_context_mode != "all_history"
            and (not self.db_path or not self.object_id or self.authoring_date is None)
        ):
            raise ValueError("Select a saved Entity and viewing date for World Context")
        if (
            self.authoring_context_enabled
            and self.db_path
            and self.object_id
            and self.object_type in {"entity", "event"}
        ):
            if self.object_type == "event":
                event_context = lookup_event_authoring_context(
                    self.db_path,
                    self.object_id,
                    context_date=self.authoring_date,
                    draft_timing=self.authoring_timing,
                    active_map_id=self.active_map_id,
                    **self._selection,
                )
                if event_context is not None:
                    event_context = self.selector.fit(
                        event_context, format_event_authoring_context
                    )
                    if event_context is None:
                        return
                    self.selector.observe(event_context)
                    context_text = format_event_authoring_context(event_context)
                    # These are numeric leak detectors, never asserted prompt facts.
                    values = [event_context.context_date]
                    values.extend(
                        item.lore_date
                        for item in (
                            *event_context.previous_events,
                            *event_context.concurrent_events,
                            *event_context.next_events,
                            *event_context.possible_overlap_events,
                            *event_context.uncertain_order_events,
                        )
                        if item.lore_date is not None
                    )
                    values.extend(
                        value
                        for relation in (
                            *event_context.direct_relations,
                            *event_context.neighborhood_relations,
                        )
                        for value in (relation.valid_from, relation.valid_to)
                        if value is not None
                    )
                    self.description_date_values = tuple(values)
            else:
                entity_context = self._lookup_entity_context()
                if entity_context is None and self.entity_context_mode != "all_history":
                    raise ValueError(
                        "World Context is unavailable. Refresh before generating."
                    )
                if entity_context is not None:
                    entity_context = select_entity_evidence(
                        entity_context,
                        include_undated=self.include_undated,
                        include_maps=self.include_maps,
                    )
                    if (
                        entity_context.mode != "all_history"
                        and not self.include_undated
                    ):
                        self.context_warnings.append(
                            "Undated baseline references excluded."
                        )
                    if entity_context.omitted_counts:
                        self.context_warnings.append(
                            "World Context limits omitted or shortened some facts."
                        )
                    entity_context = self.selector.fit(
                        entity_context, format_entity_authoring_context
                    )
                    if entity_context is None:
                        return
                    self.selector.observe(entity_context)
                    context_text = format_entity_authoring_context(entity_context)
                    values = [
                        item.event.lore_date
                        for item in entity_context.event_appearances
                        if item.event.lore_date is not None
                    ]
                    values.extend(
                        item.lore_date
                        for item in entity_context.mentions
                        if item.lore_date is not None
                    )
                    values.extend(
                        event.lore_date
                        for item in entity_context.co_appearances
                        for event in item.events
                        if event.lore_date is not None
                    )
                    values.extend(
                        value
                        for relation in (
                            *entity_context.temporal_history,
                            *entity_context.neighborhood_relations,
                        )
                        for value in (relation.valid_from, relation.valid_to)
                        if value is not None
                    )
                    if entity_context.context_date is not None:
                        values.append(entity_context.context_date)
                    self.description_date_values = tuple(values)

        self.authoring_context_used = context_text
        self._fill_evidence_slot("authoring", context_text or "")

    def _apply_spatial_to_prompt(self) -> None:
        """Inject spatial context into the prompt (mirrors ``_apply_rag_to_prompt``).

        Runs synchronously on the worker thread. ``lookup_spatial_context``
        opens its own short-lived SQLite connection so the worker never
        touches the main thread's DB connection. Silently no-ops when
        spatial context is disabled, no DB is available, or the quality
        gate fails.
        """
        if not self._has_evidence_slot("spatial"):
            return

        context_text: Optional[str] = None
        if (
            self.spatial_enabled
            and self.db_path
            and self.object_id
            and self.object_type
            and self.active_map_id
        ):
            context_text = lookup_spatial_context(
                self.db_path,
                self.object_id,
                self.object_type,
                self.active_map_id,
                self.playhead_date,
            )

        if (
            context_text
            and self.selector.budget
            and estimate_tokens(context_text) > self.selector.budget.spatial
        ):
            self.selector.dropped.add("spatial")
            context_text = None
        self.spatial_context_used = context_text
        self._fill_evidence_slot("spatial", context_text or "")

        if context_text:
            logger.debug(
                f"Applied spatial context: {len(context_text)} chars for "
                f"{self.object_type}={self.object_id} on map={self.active_map_id}"
            )

    def _configure_policy(self, policy: GroundingPolicy, root: str) -> None:
        task = dict(self._prompt_sections).get("task", "").removeprefix("[Task]\n")
        self.selector = GenerationEvidenceSelector(policy, task, root)
        self._selection: dict[str, Any] = (
            {"selector": self.selector} if policy.select or policy.typed else {}
        )
        self._instructions = policy.instructions(self._operation)

    def _allocate_evidence(self) -> None:
        """Discover the active local context on the worker thread, never in the widget."""
        if not (self._automatic or self.selector.policy.expanded):
            return
        window = self._window
        if window is None:
            settings = get_provider_settings_from_qsettings("lmstudio")
            window = active_context_window(
                settings.get("base_url", ""),
                settings.get("generation_model", ""),
                settings.get("api_key") or "",
            )
        if self._automatic:
            if (
                not window
                or window < MIN_VALIDATED_WINDOW
                or (self._budget_mode == "auto" and self.max_tokens > MAX_AUTO_OUTPUT)
            ):
                return
            self._configure_policy(GroundingPolicy("G"), self.selector.root)
        output = expanded_output(self.max_tokens, self._budget_mode)
        try:
            self.selector.budget = EvidenceBudget.allocate(
                window,
                self.prompt.get("system", "") if isinstance(self.prompt, dict) else "",
                self._instructions,
                self._prompt_sections,
                output,
            )
        except ContextBudgetError:
            if not self._automatic:
                raise
            self._configure_policy(GroundingPolicy(), self.selector.root)
            return
        self.max_tokens = output

    def prepare_context(self) -> PreparedGeneration:
        """Resolve sources once, or restore the exact frozen reviewed messages."""
        if self.prepared is None:
            self._allocate_evidence()
            self._apply_authoring_context_to_prompt()
            if not self._cancelled:
                self._apply_rag_to_prompt()
            if not self._cancelled:
                self._apply_spatial_to_prompt()
            sections = resolve_sections(self._prompt_sections, self._evidence)
            if sections:
                self._set_user_message(render_sections(sections))
            prompt = (
                self.prompt if isinstance(self.prompt, dict) else {"user": self.prompt}
            )
            if self._instructions:
                persona = (
                    prompt.get("system", "")
                    .removesuffix(DESCRIPTION_DATE_POLICY)
                    .rstrip()
                )
                prompt = {
                    **prompt,
                    "system": "\n\n".join(
                        filter(
                            None, (persona, self._instructions, DESCRIPTION_DATE_POLICY)
                        )
                    ),
                }
            if self.selector.budget:
                if not fits(self.selector.budget.window, prompt, self.max_tokens):
                    raise ContextBudgetError(
                        "Prepared messages exceed the model context window."
                    )
                for key in sorted(self.selector.dropped):
                    self.context_warnings.append(
                        f"Context budget limited {key} evidence."
                    )
            self.prepared = PreparedGeneration(
                dict(prompt),
                self.authoring_context_used,
                self.rag_context_used,
                self.spatial_context_used,
                self.description_date_values,
                self.source_references,
                tuple(self.context_warnings),
                sections,
                {
                    **self.selector.diagnostics(sections),
                    **(
                        {"output_allowance": self.max_tokens} if self._automatic else {}
                    ),
                },
            )
        prepared = self.prepared
        self.prompt = dict(prepared.prompt)
        self.authoring_context_used = prepared.authoring_context
        self.rag_context_used = prepared.rag_context
        self.spatial_context_used = prepared.spatial_context
        self.description_date_values = prepared.description_date_values
        return prepared

    def run(self) -> None:
        """Run generation in background thread."""
        try:
            prepared = self.prepare_context()
            if self._cancelled:
                return
            if self.preview_only:
                self.context_prepared.emit(prepared.to_dict())
                return

            if isinstance(self.prompt, dict):
                sys_len = len(self.prompt.get("system", ""))
                usr_len = len(self.prompt.get("user", ""))
                logger.debug(
                    f"Final prompt (dict): system={sys_len} chars, user={usr_len} chars"
                )
            # Check if provider supports streaming
            meta = self.provider.metadata()
            if meta.get("supports_streaming", False):
                # Use streaming generation
                self._run_streaming()
            else:
                # Fallback to non-streaming
                self._run_non_streaming()
        except Exception as e:
            logger.error(
                "Generation failed error_type=%s stack=%s",
                type(e).__name__,
                safe_stack(e),
            )
            if not self._cancelled:
                self.generation_error.emit(str(e))

    def _run_streaming(self) -> None:
        """Run streaming generation."""
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            async def generate() -> ModelReply:
                """Execute streaming generation and preserve its reply fields."""
                full_text = ""
                reasoning_content = ""
                tool_calls: list[dict[str, Any]] = []
                finish_reason = None
                usage: dict[str, Any] = {}
                model = ""
                system_fingerprint = None
                provider_metadata: dict[str, Any] = {}
                async for chunk in self.provider.stream_generate(
                    self.prompt,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                ):
                    delta = chunk.get("delta", "")
                    full_text += delta
                    reasoning_content += chunk.get("reasoning_delta", "")
                    tool_calls.extend(chunk.get("tool_calls_delta") or [])
                    finish_reason = chunk.get("finish_reason") or finish_reason
                    usage = chunk.get("usage") or usage
                    model = str(chunk.get("model") or model)
                    system_fingerprint = (
                        chunk.get("system_fingerprint") or system_fingerprint
                    )
                    provider_metadata.update(chunk.get("provider_metadata") or {})
                return ModelReply(
                    content=full_text,
                    reasoning_content=reasoning_content,
                    tool_calls=tool_calls,
                    finish_reason=finish_reason,
                    usage=usage,
                    model=model,
                    system_fingerprint=system_fingerprint,
                    provider_metadata=provider_metadata,
                )

            result = loop.run_until_complete(generate())
            loop.close()

            if not self._cancelled:
                if not result.content:
                    raise ValueError("The model returned no visible content")
                self.generation_complete.emit(result)

        except Exception as e:
            logger.error(
                "Streaming generation failed error_type=%s stack=%s",
                type(e).__name__,
                safe_stack(e),
            )
            if not self._cancelled:
                self.generation_error.emit(f"Streaming failed: {e}")

    def _run_non_streaming(self) -> None:
        """Run non-streaming generation."""
        try:
            result = self.provider.generate(
                prompt=self.prompt,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )

            if not self._cancelled:
                reply = ModelReply.from_provider_result(result)
                if not reply.content:
                    raise ValueError("The model returned no visible content")
                self.generation_complete.emit(reply)

        except Exception as e:
            logger.error(
                "Non-streaming generation failed error_type=%s stack=%s",
                type(e).__name__,
                safe_stack(e),
            )
            if not self._cancelled:
                self.generation_error.emit(f"Generation failed: {e}")

    def cancel(self) -> None:
        """Cancel the generation."""
        self._cancelled = True
        cancel_request = getattr(self.provider, "cancel_current_request", None)
        if callable(cancel_request):
            cancel_request()

"""Transport-independent limits and failures for optional world sharing."""

from dataclasses import dataclass
from typing import Any

from src.core.generation_experiment_names import EXPERIMENT_TOOLS

MAX_REQUEST_BYTES = 128 * 1024
MAX_OPERATIONS = 50
MAX_DEPENDENCIES = 20
MAX_TEMP_ID = 64
MAX_REQUEST_KEY = 256
MAX_RESULT_BYTES = 64 * 1024
MAX_IMAGE_RESULT_BYTES = 512 * 1024
SHARING_SCOPES = ("longform", "maps", "attachments", "images", "semantic", "generation")
PAGE_SIZE = 25
MAX_PENDING = 4
DEADLINE_SECONDS = 10.0
MEDIA_TOOLS = (
    "prepare_image_transfer",
    "verify_image_transfer",
    "prepare_image_import",
    "stage_image",
    "request_image_selection",
    "get_image_import_status",
    "discard_staged_image",
)
TOOLS = (
    EXPERIMENT_TOOLS
    + MEDIA_TOOLS
    + (
        "list_calendars",
        "read_calendar_section",
        "get_time_context",
        "browse_relationships",
        "get_capabilities",
        "describe_operations",
        "validate_changeset",
        "submit_changeset",
        "get_changeset_status",
        "get_authoring_baseline",
        "get_object_summary",
        "read_object_section",
        "read_context_section",
        "browse_facets",
        "read_longform",
        "browse_maps",
        "read_map",
        "read_map_geometry",
        "list_marker_icons",
        "list_attachments",
        "get_image_preview",
        "semantic_search",
        "search_shared_content",
        "get_active_world",
        "search_world",
        "get_object",
        "get_objects",
        "get_world_overview",
        "browse_world",
        "get_context",
        "list_connections",
    )
)
DISCLOSURE = (
    "Every AI assistant set up on this computer gets the access below, in "
    "every world. Assistants can always read saved records, relationships, "
    "calendars and the current time, and may send them to their provider. "
    "Changes on this page apply immediately."
)


CHANGE_MAPS = "change_maps"

# An operation needs every group listed for it.
OPERATION_GROUPS: dict[str, tuple[str, ...]] = {
    "create_entity": ("create",),
    "create_event": ("create",),
    "create_relation": ("create",),
    "update_entity": ("modify",),
    "update_event": ("modify",),
    "update_relation": ("modify",),
    "attach_image": ("media",),
    "create_map": (CHANGE_MAPS, "create", "media"),
    "create_map_layer": (CHANGE_MAPS, "create"),
    "update_map_layer": (CHANGE_MAPS, "modify"),
    "create_map_feature": (CHANGE_MAPS, "create"),
    "update_map_feature": (CHANGE_MAPS, "modify"),
    "create_map_state": (CHANGE_MAPS, "create"),
    "update_map_state": (CHANGE_MAPS, "modify"),
    "remove_map_state": (CHANGE_MAPS, "modify"),
}
MAP_OPERATIONS = tuple(
    name for name, groups in OPERATION_GROUPS.items() if CHANGE_MAPS in groups
)


AUTHORING_GROUPS = ("create", "modify", "media", CHANGE_MAPS)
# Saved map resources that have their own revision.
SPATIAL_KINDS = (
    "map",
    "map_layers",
    "map_feature",
    "map_feature_states",
    "map_state",
)


_MAP_CONSEQUENCES = ("border", "map", "map feature")
_HIDDEN_BORDERS = (
    "Dated borders or paths that follow these Events are affected. Turn on Maps "
    "under What assistants can read for details."
)


def without_map_context(data: dict[str, Any]) -> None:
    """Drop map names and marker labels from an entry's context."""
    for key in ("map_appearances", "shared_maps"):
        data.pop(key, None)
        data.get("omitted_counts", {}).pop(key, None)


def without_map_details(data: dict[str, Any]) -> dict[str, Any]:
    """Keep map and feature names from an assistant that may not read maps.

    Changing an Event date moves linked borders even without that permission, so
    the assistant still learns that maps are affected.
    """
    result = dict(data)
    result.pop("map_changes", None)
    timing = result.get("timing")
    if isinstance(timing, dict):
        consequences = timing.get("consequences", [])
        kept = [
            item for item in consequences if item.get("kind") not in _MAP_CONSEQUENCES
        ]
        if len(kept) != len(consequences):
            result["timing"] = dict(
                timing, consequences=kept, map_notice=_HIDDEN_BORDERS
            )
    if result.get("border_notices"):
        result["border_notices"] = [_HIDDEN_BORDERS]
    return result


def permitted_operations(
    groups: tuple[str, ...], scopes: tuple[str, ...] = SHARING_SCOPES
) -> list[str]:
    """List the operation names covered by the allowed groups.

    Changing maps also needs permission to read them.
    """
    return [
        op
        for op, needed in OPERATION_GROUPS.items()
        if set(needed) <= set(groups)
        and (CHANGE_MAPS not in needed or "maps" in scopes)
    ]


@dataclass(frozen=True)
class AccessPolicy:
    """The single set of permissions for all assistants and worlds."""

    enabled: bool = False
    scopes: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()
    review: bool = False

    @property
    def mode(self) -> str:
        """Name the effective authoring mode reported to assistants."""
        if not self.groups:
            return "read"
        return "reviewed" if self.review else "direct"

    def to_dict(self) -> dict[str, Any]:
        """Describe every choice for storage and presentation."""
        return dict(
            enabled=self.enabled,
            scopes=list(self.scopes),
            groups=list(self.groups),
            review=self.review,
        )

    @classmethod
    def from_dict(cls, data: Any) -> "AccessPolicy":
        """Allow only recognised choices. Anything malformed stays off."""
        if not isinstance(data, dict):
            return cls()

        def known(name: str, names: tuple[str, ...]) -> tuple[str, ...]:
            chosen = data.get(name)
            if not isinstance(chosen, (list, tuple)):
                return ()
            return tuple(key for key in names if key in chosen)

        return cls(
            enabled=data.get("enabled") is True,
            scopes=known("scopes", SHARING_SCOPES),
            groups=known("groups", AUTHORING_GROUPS),
            # Only an explicit false skips review.
            review=data.get("review", False) is not False,
        )


class McpFailure(ValueError):
    """A public, content-free error safe to return to a client."""

    def __init__(self, code: str, reason_code: str | None = None) -> None:
        """Retain a fixed machine-readable failure code."""
        super().__init__(code)
        self.code = code
        self.reason_code = reason_code
        self.field: str | None = None
        self.conflicts: list[dict[str, Any]] = []
        # Fixed creator-facing text about the request, never saved content.
        self.explanation = ""

    def as_result(self) -> dict[str, Any]:
        """Preserve the machine-readable cause across queued boundaries."""
        result = failure(self.code, self.reason_code)
        if self.field:
            result["field"] = self.field
        if self.conflicts:
            result["conflicts"] = self.conflicts
        if self.explanation:
            result["explanation"] = self.explanation
        return result


def failure(code: str, reason_code: str | None = None) -> dict[str, Any]:
    """Return an explicit failure, never an apparently empty successful read."""
    actions = {
        "WORLD_CHANGED": "restart_investigation",
        "STALE_CURSOR": "restart_query",
        "RESULT_TOO_LARGE": "read_smaller_section",
        "CONTEXT_LIMIT": "use_connections_or_object_sections",
        "BUSY": "retry_later",
        "TIMEOUT": "retry_smaller_request",
        "UNAVAILABLE": "open_kraken_select_world_enable_sharing",
        "TRANSIENT_FAILURE": "retry_with_backoff",
        "INVALID_DATE": "supply_valid_lore_day",
        "PROTOCOL_ERROR": "check_connector_version",
        "INTERNAL_ERROR": "report_local_error",
        "SCOPE_DISABLED": "ask_user_to_allow_this_in_kraken_settings_integrations",
    }
    reasons = {
        "UNAVAILABLE": "NO_ACTIVE_SESSION",
        "INVALID_DATE": "INVALID_LORE_DAY",
        "STALE_CURSOR": "INVALID_OR_EXPIRED_CURSOR",
        "BUSY": "CONCURRENCY_LIMIT_REACHED",
        "TIMEOUT": "REQUEST_DEADLINE_EXCEEDED",
        "TRANSIENT_FAILURE": "CONNECTION_INTERRUPTED",
        "PROTOCOL_ERROR": "INVALID_BRIDGE_RESPONSE",
    }
    recovery = {
        "INBOX_NOT_CONFIGURED": "choose_image_transfer_parent_in_kraken_integrations",
        "INBOX_OUTSIDE_PARENT": "choose_workspace_under_approved_parent_or_change_parent_in_kraken",
        "INBOX_PARENT_CHANGED": "reselect_image_transfer_parent_in_kraken",
        "INBOX_UNAVAILABLE": "check_local_workspace_or_use_native_picker",
        "INBOX_VERIFY_REQUIRED": "prepare_image_transfer_for_current_workspace",
        "INBOX_INCOMPLETE": "write_exact_bytes_in_place_before_verification",
        "INBOX_PROOF_FAILED": "write_exact_challenge_without_newline_then_verify",
        "IMAGE_REJECTED": "use_a_complete_static_png_jpeg_or_webp",
        "IMAGE_PIXELS": "reduce_image_to_64_million_pixels",
        "IMAGE_ROTATION": "apply_camera_rotation_and_remove_its_tag",
        "IMAGE_PURPOSE": "use_gallery_image_or_map_background",
        "IMAGE_LIMIT": "use_files_within_get_capabilities_media_import_limits",
        "IMAGE_DIGEST_FORMAT": "supply_hex_sha256_of_the_file",
        "IMAGE_DIGEST": "recompute_sha256_then_reserve_and_write_the_file_again",
        "IMAGE_QUOTA": "discard_staged_images_or_resolve_proposals",
        "INVALID_OPERATION": "call_describe_operations_and_compare_fields",
        "CONFIRM_TIMING": (
            "send_timing_fingerprint_from_validate_changeset_of_the_same_changeset"
            "_as_changeset_confirmation_user_approval_does_not_replace_it"
        ),
        "STALE_OBJECT": "compare_original_read_with_current_record_before_retry",
        "STALE_GALLERY": "review_gallery_changes_before_retry",
        "SHAPE_CHANGED": "discard_received_parts_and_read_the_shape_from_offset_0",
        "OBJECT_ALREADY_ON_MAP": "update_the_existing_feature_in_conflicts_instead",
        "UNKNOWN_ICON": "choose_an_id_from_list_marker_icons",
        "ICON_NEEDS_MARKER": "set_icons_on_point_features_only",
        "FEATURE_LOCKED": "ask_user_to_unlock_this_layer_in_kraken",
        "INVALID_GEOMETRY": "supply_a_complete_valid_shape_with_coordinates_from_0_to_1",
        "GEOMETRY_TYPE": "match_position_or_geometry_to_the_feature_type",
        "MISSING_MAP": "browse_maps_and_use_a_current_map_id",
        "MISSING_FEATURE": "read_map_and_use_a_current_feature_id",
        "MISSING_STATE": "read_the_states_section_and_use_a_current_state_id",
        "MISSING_LAYER": "read_the_layers_section_and_use_a_current_layer_id",
        "LAYER_NOT_GROUP": "choose_a_layer_with_accepts_features_true",
        "LAYER_PROTECTED": "change_the_name_or_order_of_another_layer",
        "STATE_TIME_TAKEN": "choose_another_time_or_update_the_state_in_conflicts",
        "STATE_TIMING": "supply_either_lore_date_or_event_with_endpoint_and_offset",
        "EVENT_DATE_UNAVAILABLE": "use_an_event_with_an_exact_date_or_supply_lore_date",
        "STATES_REVISION_REQUIRED": "supply_expected_states_revision_from_the_states_read",
        "OPERATION_LIMIT": "reduce_batch_size_without_splitting_atomic_changes",
        "REQUEST_TOO_LARGE": "reduce_encoded_request_size",
        "NOT_ALLOWED_IN_SETTINGS": "ask_user_to_allow_this_in_kraken_settings_integrations",
        "ACCESS_CHANGED": "check_get_capabilities_then_retry",
        "REVALIDATE_CHANGESET": "compare_original_read_with_current_record_before_retry",
        "CONFIGURE_CONNECTOR_PROFILE": "open_kraken_integrations_client_connections_then_restart_client",
        "PROFILE_CONFLICT": "resolve_profile_in_kraken_client_connections",
        "PROFILE_INVALID": "check_profile_in_kraken_client_connections",
        "KEYRING_UNAVAILABLE": "unlock_operating_system_keyring",
        "IDENTITY_REJECTED": "check_connector_profile_and_credential_storage",
        "NO_ACTIVE_SESSION": "open_kraken_select_world_enable_sharing",
        "SHARING_DISABLED": "enable_sharing_locally",
        "SESSION_ENDED": "rediscover_session_and_restart_investigation",
        "NO_WORLD_SELECTED": "open_world_and_enable_sharing",
        "WORLD_NOT_READY": "wait_for_world_loading_then_enable_sharing",
        "APP_UNREACHABLE": "check_kraken_running_and_rediscover",
        "AUTH_REQUIRED": "rediscover_session_and_restart_investigation",
        "UNSAFE_DISCOVERY": "check_local_connector_permissions",
        "INVALID_DISCOVERY": "restart_local_sharing",
        "LORE_DAY_REQUIRED": "supply_lore_day",
        "NO_ACTIVE_CALENDAR": "select_calendar_locally_or_supply_calendar_id",
        "DATABASE_BUSY": "retry_with_backoff",
        "LOCAL_RUNTIME_UNAVAILABLE": "check_connector_installation",
    }
    reason = reason_code or reasons.get(code, code)
    result = {
        "schema_version": 1,
        "status": code,
        "data": None,
        "reason_code": reason,
        "retryable": code in {"BUSY", "TIMEOUT", "TRANSIENT_FAILURE"}
        or reason == "APP_UNREACHABLE",
        "restart_required": code in {"WORLD_CHANGED", "STALE_CURSOR"}
        or reason
        in {
            "SESSION_ENDED",
            "SHARING_DISABLED",
            "NO_WORLD_SELECTED",
            "WORLD_NOT_READY",
            "AUTH_REQUIRED",
            "NO_ACTIVE_SESSION",
        },
        "suggested_action": recovery.get(reason, actions.get(code, "check_request")),
    }
    if result["retryable"]:
        result["retry_after_ms"] = 250
    if reason == "LORE_DAY_REQUIRED":
        result["required_fields"] = ["lore_day"]
    return result

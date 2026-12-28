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
    "prepare_upload",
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


OPERATION_GROUPS = {
    "create_entity": "create",
    "create_event": "create",
    "create_relation": "create",
    "update_entity": "modify",
    "update_event": "modify",
    "update_relation": "modify",
    "attach_image": "media",
}


AUTHORING_GROUPS = ("create", "modify", "media")


def permitted_operations(groups: tuple[str, ...]) -> list[str]:
    """List the operation names covered by the allowed groups."""
    return [op for op, group in OPERATION_GROUPS.items() if group in groups]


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

    def as_result(self) -> dict[str, Any]:
        """Preserve the machine-readable cause across queued boundaries."""
        result = failure(self.code, self.reason_code)
        if self.field:
            result["field"] = self.field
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
        "UPLOAD_PURPOSE": "use_gallery_image_or_map_background",
        "UPLOAD_BUSY": "wait_for_other_uploads_then_run_the_same_command_again",
        "UPLOAD_LIMIT": "use_a_file_within_get_capabilities_media_import_limits",
        "UPLOAD_DIGEST_FORMAT": "supply_hex_sha256_of_the_file",
        "UPLOAD_QUOTA": "discard_staged_images_or_resolve_proposals",
        "UPLOAD_ENDED": "prepare_a_new_upload",
        "UPLOAD_OFFSET": "run_the_same_command_again",
        "UPLOAD_INCOMPLETE": "run_the_same_command_again",
        "UPLOAD_TOO_LONG": "prepare_a_new_upload_with_current_file_size",
        "UPLOAD_DIGEST": "recompute_digest_and_prepare_a_new_upload",
        "UPLOAD_STORAGE": "check_local_disk_space_and_permissions",
        "INVALID_OPERATION": "check_operation_fields_against_changeset_schema",
        "STALE_OBJECT": "compare_original_read_with_current_record_before_retry",
        "STALE_GALLERY": "review_gallery_changes_before_retry",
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

"""Settings boundaries: drafts, backend acknowledgements and embedded forms."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PySide6.QtCore import QSettings

from src.commands.settings_commands import ApplyWorldSettingsCommand
from src.core.ai_generation import AIGenerationPreferences
from src.core.settings_registry import (
    BY_ID,
    DESCRIPTION_FONT_KEY,
    DUOSPACE_FONT_CHOICE,
    FOCUS_FULLSCREEN_KEY,
    FOCUS_WRITING_WIDTH_KEY,
    SettingsDraft,
)
from src.gui.widgets.settings_center import SettingsCenter
from src.services.local_settings import (
    LocalSettingsAdapter,
    read_ai_preferences,
    write_ai_preferences,
)
from src.services.repositories.settings_repository import (
    META_KEYS,
    POLICY_KEY,
    SettingsRepository,
)
from src.services.settings_snapshot import SettingsSnapshotWorker, world_snapshot

pytestmark = pytest.mark.ci_fast


def test_world_refresh_uses_the_graph_coordinator():
    from src.app.settings_composition import _refresh_world_consumers

    window = Mock()
    _refresh_world_consumers(window, {})
    window.data_coordinator.load_graph_data.assert_called_once_with()
    window.worker.load_graph_data.assert_not_called()


def test_center_uses_theme_surface_and_keeps_keyboard_ownership(
    qtbot, init_theme_manager
):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from src.core.theme_manager import ThemeManager

    view = SettingsCenter()
    qtbot.addWidget(view)
    view.show()
    assert view.grab().toImage().pixelColor(2, 2) == QColor(
        ThemeManager().get_theme()["app_bg"]
    )
    qtbot.keyClick(view.search, Qt.Key.Key_Return)
    assert view.isVisible()
    with qtbot.waitSignal(view.close_requested):
        qtbot.keyClick(view.search, Qt.Key.Key_Escape)
    assert view.isVisible()


def test_draft_merges_external_changes_and_resolves_conflicts():
    draft = SettingsDraft()
    draft.replace({"a": [1], "b": False})
    draft.values["a"] = [2]
    draft.merge({"a": [3], "b": True})
    assert draft.values == {"a": [2], "b": True}
    assert draft.conflicts == {"a": [3]}
    draft.resolve("a", keep_edit=True)
    assert draft.changes() == {"a": [2]}
    draft.acknowledge({"a": [2]})
    assert not draft.changes()


def test_acknowledgement_preserves_edit_made_while_saving():
    draft = SettingsDraft()
    draft.replace({"x": 1})
    draft.values["x"] = 3
    draft.acknowledge({"x": 2})
    assert draft.changes() == {"x": 3}


@pytest.fixture
def local(tmp_path, monkeypatch):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr("src.services.secret_store.get_api_key", lambda provider: "")
    monkeypatch.setattr("src.services.secret_store.read_api_key", lambda provider: "")
    monkeypatch.setattr("src.services.secret_store.set_api_key", lambda *args: True)
    return LocalSettingsAdapter(settings)


def test_legacy_seed_is_frozen_across_worlds_and_resets(local):
    local.settings.setValue("wiki/auto_create_relations", True)
    local.settings.setValue("ai_search_excluded_attrs", "secret, private")
    first = local.legacy_seed()
    local.settings.setValue("wiki/auto_create_relations", False)
    local.reset_preferences()
    assert local.legacy_seed() == first
    assert first["auto_relations"] is True
    assert first["excluded_attributes"] == ["secret", "private"]


def test_portable_ai_cache_round_trips_all_scalar_values(local):
    preferences = AIGenerationPreferences(
        persona="",
        max_tokens=1024,
        budget_mode="manual",
        operation="condense",
        include_undated=True,
        temperature_percent=0,
        rag_enabled=False,
        rag_limit=0,
        spatial_enabled=True,
        filter_reasoning=False,
        audit_enabled=True,
        selected_entity_template_id="entity-task",
        selected_event_template_id="event-task",
        entity_prompt_draft="",
        event_prompt_draft="Keep this draft",
    )
    local.settings.setValue("ai_gen_entity_world_context_enabled", False)
    write_ai_preferences(local.settings, preferences.to_dict())
    assert read_ai_preferences(local.settings) == preferences
    assert (
        local.settings.value("ai_gen_entity_world_context_enabled", type=bool) is False
    )
    write_ai_preferences(local.settings, {"entity_prompt_draft": "updated"})
    assert read_ai_preferences(local.settings).event_prompt_draft == "Keep this draft"


@pytest.mark.parametrize(
    ("legacy_limit", "budget_mode"), [(None, "auto"), ("bad", "auto"), (256, "manual")]
)
def test_incomplete_legacy_ai_seed_is_frozen(local, legacy_limit, budget_mode):
    if legacy_limit is not None:
        local.settings.setValue("ai_gen_max_tokens", legacy_limit)
    local.settings.setValue("ai_gen_operation", "revise")
    local.settings.setValue("ai_gen_include_undated", "false")
    seed = local.legacy_ai_preferences()
    assert seed["budget_mode"] == budget_mode
    assert seed["operation"] == "revise"
    assert seed["include_undated"] is False

    write_ai_preferences(local.settings, {"budget_mode": "auto", "operation": "custom"})
    assert local.legacy_ai_preferences() == seed


def test_read_only_world_with_no_ai_record_publishes_defaults(tmp_path):
    from src.services.db_service import DatabaseService

    path = str(tmp_path / "read-only.kraken")
    writable = DatabaseService(path)
    writable.connect()
    writable.close()
    read_only = DatabaseService(path, read_only=True)
    read_only.connect()
    try:
        result = []
        endpoint = SettingsSnapshotWorker(lambda: read_only)
        endpoint.loaded.connect(result.append)
        endpoint.load(
            {
                "database": read_only.db_path,
                "token": "read-only",
                "ai_seed": AIGenerationPreferences(operation="revise").to_dict(),
            }
        )
        assert result[0]["values"]["world.ai"] == AIGenerationPreferences().to_dict()
        assert result[0]["writable"] is False
        assert read_only.get_ai_generation_preferences() is None
    finally:
        read_only.close()


def test_targeted_resets_preserve_resources_credentials_and_worlds(local):
    preserved = {
        "world_storage/active_world_path": "world",
        "world_storage/external_database_approvals": "trusted",
        "named_layouts": "resource",
        "raster/brush_presets": "resource",
        "SpellCheck/api_key": "legacy",
        "settings_center/sentinel": "keep",
    }
    for key, value in preserved.items():
        local.settings.setValue(key, value)
    local.settings.setValue("longform_auto_refresh", False)
    local.settings.setValue("workspace_layout", "temporary")
    local.reset_preferences()
    assert local.settings.value("workspace_layout") == "temporary"
    local.reset_workspace()
    assert not local.settings.contains("workspace_layout")
    for key, value in preserved.items():
        assert local.settings.value(key) == value


def test_credential_failure_retains_plaintext_and_failed_draft(local, monkeypatch):
    local.settings.setValue("SpellCheck/api_key", "legacy")
    monkeypatch.setattr("src.services.secret_store.set_api_key", lambda *args: False)
    assert local.migrate_credentials()
    assert local.settings.value("SpellCheck/api_key") == "legacy"
    saved, errors = local.save(
        {"longform_auto_refresh": False, "secret.languagetool.api_key": "new"}
    )
    assert saved == {"longform_auto_refresh": False}
    assert errors
    assert local.settings.value("SpellCheck/api_key") == "legacy"


def test_policy_initialization_is_idempotent_and_undo_restores_absence(db_service):
    repo = SettingsRepository(db_service.require_connection())
    repo.ensure_policy({"auto_relations": True, "excluded_attributes": ["private"]})
    repo.ensure_policy({"auto_relations": False})
    assert repo.policy()["auto_relations"] is True
    before = repo.raw(POLICY_KEY)
    snapshot = world_snapshot(db_service)
    command = ApplyWorldSettingsCommand(
        {"world.theme": "light_mode", "world.auto_relations": False},
        {key: snapshot[key] for key in ("world.theme", "world.auto_relations")},
    )
    assert command.execute(db_service).success
    assert repo.raw("world_theme") == "light_mode"
    command.undo(db_service)
    assert repo.raw("world_theme") is None
    assert repo.raw(POLICY_KEY) == before


def test_stale_world_patch_has_no_partial_writes(db_service):
    repo = SettingsRepository(db_service.require_connection())
    repo.ensure_policy({})
    command = ApplyWorldSettingsCommand(
        {"world.theme": "light_mode", "world.auto_relations": True},
        {"world.auto_relations": True},
    )
    assert not command.execute(db_service).success
    assert repo.raw("world_theme") is None
    assert repo.policy()["auto_relations"] is False


def test_world_command_roundtrip_preserves_target_and_exact_undo(db_service):
    SettingsRepository(db_service.require_connection()).ensure_policy({})
    command = ApplyWorldSettingsCommand(
        {"world.theme": "light_mode"}, {"world.theme": ""}, db_service.db_path
    )
    restored = ApplyWorldSettingsCommand.from_dict(command.to_dict())
    assert restored.database == db_service.db_path
    assert restored.execute(db_service).success
    undo = ApplyWorldSettingsCommand.from_dict(restored.to_dict())
    undo.undo(db_service)
    assert world_snapshot(db_service)["world.theme"] == ""


def test_registry_search_never_uses_values_or_resets_credentials():
    assert BY_ID["world.ai"].matches("persona")
    assert BY_ID["world.auto_relations"].matches("wikilinks")
    assert not BY_ID["secret.openai"].resettable


def test_embedded_center_construction_has_no_persistence(
    qtbot, init_theme_manager, monkeypatch, local
):
    write = Mock(side_effect=AssertionError("Opening settings must not write"))
    monkeypatch.setattr("src.services.secret_store.set_api_key", write)
    view = SettingsCenter()
    qtbot.addWidget(view)
    view.render_values(local.snapshot())
    view.controls["longform_auto_refresh"].setChecked(False)
    assert not write.called
    assert view.collect()["longform_auto_refresh"] is False
    assert not view.ai.isWindow()


def test_embedded_world_forms_preserve_values(qtbot, init_theme_manager, db_service):
    from src.core.calendar import CalendarConfig

    db_service.insert_calendar_config(CalendarConfig.create_default())
    calendar = db_service.get_all_calendar_configs()[0]
    db_service.set_active_calendar_config(calendar.id)
    SettingsRepository(db_service.require_connection()).ensure_policy({})
    values = world_snapshot(db_service)
    view = SettingsCenter()
    qtbot.addWidget(view)
    view.build_world_pages(
        {"values": values, "tags": [], "entity_types": [], "relation_types": []}
    )
    view.render_values(values)
    view.show()
    view.navigate("world.calendar")
    assert view.selected_target()[:2] == ("world", "Timeline")
    assert not view.calendar.isWindow()
    assert not view.grouping.isWindow()
    assert view.calendar.isVisibleTo(view)
    assert view.grouping.isVisibleTo(view)
    assert view.calendar.draft_config() == values["world.calendar"]
    assert view.grouping.draft_config() is None
    view.search.setText("calendar")
    assert view.navigation.count() == 1
    assert "This World" in view.navigation.item(0).text()


@pytest.fixture
def settings_coordinator(qtbot, init_theme_manager, local, db_service):
    from PySide6.QtWidgets import QWidget

    from src.app.coordinators.settings_coordinator import SettingsCoordinator
    from src.core.calendar import CalendarConfig

    parent = QWidget()
    qtbot.addWidget(parent)
    calendar = CalendarConfig.create_default()
    db_service.insert_calendar_config(calendar)
    db_service.set_active_calendar_config(calendar.id)
    SettingsRepository(db_service.require_connection()).ensure_policy({})
    submitted = []
    coordinator = SettingsCoordinator(
        lambda: {"database": db_service.db_path, "name": "Test World"},
        submitted.append,
        parent,
        local,
    )
    coordinator.open_settings()
    coordinator.on_snapshot(
        {
            "token": coordinator._token,
            "database": db_service.db_path,
            "values": world_snapshot(db_service),
            "tags": [],
            "entity_types": [],
            "relation_types": [],
            "writable": True,
        }
    )
    return coordinator, submitted


@pytest.mark.parametrize(
    "scope,state,failed",
    [
        ("entity", "completed", 0),
        ("all", "failed", 1),
        ("all", "cancelled", 0),
        ("all", "completed", 1),
        ("all", "completed", 0),
    ],
)
def test_only_matching_successful_full_job_marks_policy(
    settings_coordinator, scope, state, failed
):
    coordinator, _ = settings_coordinator
    marked = []
    coordinator.index_rebuilt.connect(marked.append)
    request = coordinator.begin_rebuild(scope)
    assert coordinator.begin_rebuild(scope) is None
    snapshot = dict(
        database=request["database"],
        request_ids=[request["request_id"]],
        session="current",
        job_id="job",
        state="queued",
    )
    coordinator.on_rebuild_state(snapshot)
    for stale in (
        dict(session="old"),
        dict(job_id="other"),
        dict(request_ids=["other"]),
        dict(database="different"),
    ):
        coordinator.on_rebuild_state(dict(snapshot, state="cancelled", **stale))
        assert coordinator.rebuild_request is request
    coordinator.on_rebuild_state(dict(snapshot, state=state, failed=failed))
    assert coordinator.rebuild_request is None
    assert bool(marked) == (scope == "all" and state == "completed" and not failed)


def test_rejected_dispatch_allows_retry_before_job_creation(settings_coordinator):
    coordinator, _ = settings_coordinator
    request = coordinator.begin_rebuild("all")
    coordinator.on_rebuild_state(
        {
            "request_ids": [request["request_id"]],
            "database": request["database"],
            "state": "failed",
        }
    )
    retry = coordinator.begin_rebuild("all")
    assert retry["request_id"] != request["request_id"]


def test_world_switch_drops_pending_rebuild(settings_coordinator, monkeypatch):
    coordinator, _ = settings_coordinator
    request = coordinator.begin_rebuild("all")
    monkeypatch.setattr(coordinator, "_context", lambda: {"database": ""})
    coordinator.refresh_world()
    assert coordinator.rebuild_request is None
    marked = []
    coordinator.index_rebuilt.connect(marked.append)
    coordinator.on_rebuild_state(
        dict(
            database=request["database"],
            request_ids=[request["request_id"]],
            state="completed",
            failed=0,
        )
    )
    assert not marked


def test_changed_exclusions_keep_rebuild_warning(db_service):
    repository = SettingsRepository(db_service.require_connection())
    with repository.transaction():
        repository.restore(
            POLICY_KEY,
            '{"version":1,"excluded_attributes":["private"],"index_requires_rebuild":true}',
        )
    endpoint = SettingsSnapshotWorker(lambda: db_service)
    request = dict(database=db_service.db_path, full=True, excluded_attributes=[])
    endpoint.mark_index_rebuilt(request)
    assert repository.policy()["index_requires_rebuild"]
    endpoint.mark_index_rebuilt(dict(request, excluded_attributes=["private"]))
    assert not repository.policy()["index_requires_rebuild"]


def test_open_navigate_search_and_cancel_write_nothing(settings_coordinator, local):
    coordinator, submitted = settings_coordinator
    assert not coordinator.draft.changes()
    view = coordinator.view
    view.controls["longform_auto_refresh"].setChecked(False)
    view.navigate("world.theme")
    view.search.setText("backup")
    coordinator.cancel()
    assert not submitted
    assert local.snapshot()["longform_auto_refresh"] is True
    coordinator.open_settings("longform_auto_refresh")
    assert coordinator.view.controls["longform_auto_refresh"].isChecked()


def test_read_failure_disables_world_pages_and_contextual_writes(settings_coordinator):
    coordinator, submitted = settings_coordinator
    availability = []
    coordinator.world_availability_changed.connect(
        lambda enabled, reason: availability.append((enabled, reason))
    )
    coordinator.on_snapshot(
        {
            "token": coordinator._token,
            "database": coordinator._database,
            "error": "World configuration could not be loaded.",
        }
    )
    assert availability == [(False, "World configuration could not be loaded.")]
    assert not coordinator.view.pages[("world", "Writing")].isEnabled()
    coordinator.set_contextual("world.auto_relations", True)
    assert not submitted


def test_corrupt_lexicon_leaves_ai_snapshot_and_writes_available(
    settings_coordinator, db_service
):
    coordinator, _ = settings_coordinator
    repo = SettingsRepository(db_service.require_connection())
    repo.restore(META_KEYS["world.lexicon"], "{")
    saved = AIGenerationPreferences(persona="World persona").to_dict()
    db_service.set_ai_generation_preferences(saved)
    endpoint = SettingsSnapshotWorker(lambda: db_service)
    endpoint.loaded.connect(coordinator.on_snapshot)
    observed = []
    coordinator.ai_preferences_loaded.connect(lambda *args: observed.append(args))
    endpoint.load({"token": coordinator._token, "database": db_service.db_path})
    assert observed == [(saved, True)]
    assert not coordinator.view.pages[("world", "Writing")].isEnabled()

    coordinator._execute = Mock(return_value=False)
    updated = saved | {"temperature_percent": 50}
    assert coordinator.submit_ai_preferences(updated, saved) is None
    coordinator._execute.return_value = True
    command_id = coordinator.submit_ai_preferences(updated, saved)
    command = coordinator._execute.call_args.args[0]
    assert command_id == command.command_id
    assert command.execute(db_service).success
    assert db_service.get_ai_generation_preferences() == updated
    command.undo(db_service)
    assert db_service.get_ai_generation_preferences() == saved
    assert repo.raw(META_KEYS["world.lexicon"]) == "{"


def test_apply_waits_for_world_acknowledgement(settings_coordinator, db_service):
    coordinator, submitted = settings_coordinator
    view = coordinator.view
    view.controls["world.auto_relations"].setChecked(True)
    coordinator.apply()
    assert len(submitted) == 1
    assert "world.auto_relations" in coordinator.draft.changes()
    result = submitted[0].execute(db_service)
    result.data["command_id"] = submitted[0].command_id
    coordinator.on_command_finished(result)
    assert not coordinator.draft.changes()
    assert SettingsRepository(db_service.require_connection()).policy()[
        "auto_relations"
    ]


def test_partial_failure_keeps_only_failed_drafts(settings_coordinator, monkeypatch):
    coordinator, submitted = settings_coordinator
    coordinator.view.controls["longform_auto_refresh"].setChecked(False)
    coordinator.view.controls["secret.openai"].setText("new")
    monkeypatch.setattr("src.services.secret_store.set_api_key", lambda *args: False)
    coordinator.apply()
    assert coordinator.draft.changes() == {"secret.openai": "new"}
    assert "Could not save" in coordinator.view.message.text()
    assert not submitted


def test_world_apply_failure_retains_world_draft(settings_coordinator):
    from src.core.command import CommandResult

    coordinator, submitted = settings_coordinator
    coordinator.view.controls["world.auto_relations"].setChecked(True)
    coordinator.apply()
    result = CommandResult(
        False, "Database unavailable", data={"command_id": submitted[0].command_id}
    )
    coordinator.on_command_finished(result)
    assert coordinator.draft.changes()["world.auto_relations"] is True
    assert coordinator.view.stack.isEnabled()


def test_ok_releases_dictionary_only_after_settings_save_succeeds(
    settings_coordinator, db_service
):
    from src.core.command import CommandResult

    coordinator, submitted = settings_coordinator
    view = coordinator.view
    guard = coordinator.dictionary_transition = Mock(return_value=False)
    release = coordinator.dictionary_release = Mock()
    view.controls["world.auto_relations"].setChecked(True)
    view.ok_button.click()
    assert not submitted
    assert view.stack.currentWidget() is view.relation_dictionary
    release.assert_not_called()

    guard.return_value = True
    view.ok_button.click()
    coordinator.on_command_finished(
        CommandResult(
            False, "Save failed", data={"command_id": submitted[0].command_id}
        )
    )
    assert view.isVisible()
    release.assert_not_called()

    view.ok_button.click()
    result = submitted[-1].execute(db_service)
    result.data["command_id"] = submitted[-1].command_id
    coordinator.on_command_finished(result)
    assert not view.isVisible()
    release.assert_called_once_with()


def test_external_contextual_change_creates_conflict(settings_coordinator):
    coordinator, _ = settings_coordinator
    coordinator.view.controls["SpellCheck/language"].setText("de-DE")
    coordinator.set_contextual("SpellCheck/language", "fr-FR")
    assert coordinator.draft.conflicts == {"SpellCheck/language": "fr-FR"}
    assert coordinator.view.controls["SpellCheck/language"].text() == "de-DE"


def test_stale_world_snapshot_cannot_replace_active_draft(settings_coordinator):
    coordinator, _ = settings_coordinator
    previous = deepcopy(coordinator.world_values)
    coordinator.on_snapshot({"token": "old", "database": "old", "values": {}})
    assert coordinator.world_values == previous


def test_world_transition_clears_vocabulary_and_rejects_old_response(
    settings_coordinator,
):
    coordinator, _ = settings_coordinator
    old = deepcopy(coordinator.world_data)
    old["relation_vocabulary"] = {"married": {"forward_label": "Spouse"}}
    snapshots = []
    coordinator.relation_vocabulary_changed.connect(snapshots.append)
    coordinator.on_snapshot(old)
    assert snapshots[-1] == old["relation_vocabulary"]

    coordinator._context = lambda: {"database": "different.kraken", "name": "Other"}
    coordinator.refresh_world()
    assert snapshots[-1] == {}
    coordinator.on_snapshot(old)
    assert snapshots[-1] == {}


def test_world_scope_apply_preserves_kraken_draft(settings_coordinator, db_service):
    coordinator, submitted = settings_coordinator
    coordinator.view.controls["longform_auto_refresh"].setChecked(False)
    coordinator.view.controls["world.auto_relations"].setChecked(True)
    coordinator.apply(world_only=True)
    result = submitted[0].execute(db_service)
    result.data["command_id"] = submitted[0].command_id
    coordinator.on_command_finished(result)
    assert coordinator.draft.changes() == {"longform_auto_refresh": False}


def test_invalid_calendar_blocks_local_writes(settings_coordinator, local):
    coordinator, submitted = settings_coordinator
    coordinator.view.controls["longform_auto_refresh"].setChecked(False)
    coordinator.view.calendar.leap_table.item(0, 0).setText("invalid")
    coordinator.apply()
    assert not submitted
    assert local.snapshot()["longform_auto_refresh"] is True
    assert "whole numbers" in coordinator.view.message.text()


def test_workspace_reset_runs_after_shutdown_state_is_saved(local):
    local.request_workspace_reset()
    local.settings.setValue("workspace_layout", "saved on shutdown")
    local.apply_pending_workspace_reset()
    assert not local.settings.contains("workspace_layout")
    local.settings.setValue("workspace_layout", "new session")
    local.apply_pending_workspace_reset()
    assert local.settings.value("workspace_layout") == "new session"


def test_populated_tag_world_loads_and_tag_colors_undo_exactly(db_service):
    """Basic tag records omit colour; snapshot loading must enrich them explicitly."""
    from src.core.events import Event
    from src.services.settings_snapshot import SettingsSnapshotWorker

    event = Event(name="Tagged event", lore_date=1.0)
    db_service.insert_event(event)
    db_service.assign_tag_to_event(event.id, "Northwatch")
    endpoint = SettingsSnapshotWorker(lambda: db_service)
    results = []
    endpoint.loaded.connect(results.append)
    endpoint.load({"token": "current", "database": db_service.db_path})
    payload = results[0]
    assert "error" not in payload
    assert payload["tags"][0]["name"] == "Northwatch"
    assert payload["tags"][0]["count"] == 1
    assert payload["values"]["world.tag_colors"]["Northwatch"]
    original = db_service.get_tag_by_name("Northwatch")["color"]
    command = ApplyWorldSettingsCommand(
        {"world.tag_colors": {"Northwatch": "#123456"}},
        {"world.tag_colors": payload["values"]["world.tag_colors"]},
    )
    assert command.execute(db_service).success
    command.undo(db_service)
    assert db_service.get_tag_by_name("Northwatch")["color"] == original


def _refresh_tag_snapshot(coordinator, db_service):
    from src.services.settings_snapshot import SettingsSnapshotWorker

    endpoint = SettingsSnapshotWorker(lambda: db_service)
    endpoint.loaded.connect(coordinator.on_snapshot)
    endpoint.load({"token": coordinator._token, "database": db_service.db_path})


def test_empty_grouping_refreshes_tags_and_applies_with_undo(
    settings_coordinator, db_service
):
    from src.core.events import Event

    coordinator, submitted = settings_coordinator
    form = coordinator.view.grouping
    assert form.list_widget.count() == 0
    event = Event(name="Tagged later", lore_date=1.0)
    db_service.insert_event(event)
    db_service.assign_tag_to_event(event.id, "Bestril")
    _refresh_tag_snapshot(coordinator, db_service)
    assert form.list_widget.count() == 1
    widget = form.tag_items["Bestril"][1]
    assert widget.event_count == 1
    assert not coordinator.draft.changes()
    coordinator.open_settings("world.grouping")
    _refresh_tag_snapshot(coordinator, db_service)
    assert coordinator.view.grouping is form
    assert form.tag_items["Bestril"][1] is widget
    widget.set_checked(True)
    coordinator.apply()
    command = submitted[-1]
    result = command.execute(db_service)
    assert result.success
    assert world_snapshot(db_service)["world.grouping"] == {
        "tag_order": ["Bestril"],
        "mode": "DUPLICATE",
    }
    command.undo(db_service)
    assert world_snapshot(db_service)["world.grouping"] is None


def test_grouping_refresh_preserves_drafts_focus_order_and_counts(
    settings_coordinator, db_service, qtbot
):
    from src.core.events import Event

    coordinator, submitted = settings_coordinator
    event = Event(name="Multiple tags", lore_date=1.0)
    db_service.insert_event(event)
    for name in ("Alpha", "Beta"):
        db_service.assign_tag_to_event(event.id, name)
    _refresh_tag_snapshot(coordinator, db_service)
    form = coordinator.view.grouping
    for _, widget in form.tag_items.values():
        widget.set_checked(True)
    form._move_item(1, 0)
    form.radio_first_match.setChecked(True)
    widget = form.tag_items["Beta"][1]
    widget.tag_color = "#123456"
    widget.color_button.set_color(widget.tag_color)
    widget.color_changed.emit("Beta", widget.tag_color)
    coordinator.view.controls["longform_auto_refresh"].setChecked(False)
    coordinator.view.navigate("world.grouping")
    widget.checkbox.setFocus()
    qtbot.waitUntil(widget.checkbox.hasFocus)
    extra = Event(name="More Beta events", lore_date=2.0)
    db_service.insert_event(extra)
    db_service.assign_tag_to_event(extra.id, "Beta")
    db_service.assign_tag_to_event(extra.id, "Gamma")
    _refresh_tag_snapshot(coordinator, db_service)
    assert form.tag_items["Beta"][1] is widget
    assert widget.checkbox.hasFocus()
    assert widget.event_count == 2
    assert widget.tag_color == "#123456"
    assert form.colors["Beta"] == "#123456"
    assert form.draft_config() == {
        "tag_order": ["Beta", "Alpha"],
        "mode": "FIRST_MATCH",
    }
    assert not form.tag_items["Gamma"][1].is_checked()
    assert not coordinator.view.controls["longform_auto_refresh"].isChecked()
    assert not submitted


def test_grouping_refresh_keeps_missing_selected_tags_without_implicit_edits(
    qtbot, init_theme_manager
):
    from PySide6.QtCore import QCoreApplication, QEvent

    from src.gui.widgets.settings_forms import GroupingSettingsForm

    config = {"tag_order": ["Beta", "Alpha"], "mode": "FIRST_MATCH"}
    form = GroupingSettingsForm([], config)
    qtbot.addWidget(form)
    assert form.draft_config() == config
    beta = form.tag_items["Beta"][1]
    form.refresh_tags(
        [
            {"name": "Alpha", "color": "#123456", "count": 2},
            {"name": "Unused", "color": "#654321", "count": 1},
        ],
        config,
    )
    assert form.tag_items["Beta"][1] is beta
    assert beta.event_count == 0
    assert form.tag_items["Alpha"][1].event_count == 2
    assert form.draft_config() == config
    form.refresh_tags([], config)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert set(form.tag_items) == {"Alpha", "Beta"}
    assert form.draft_config() == config


def test_saved_grouping_reorders_existing_rows_without_deleting_widgets(
    qtbot, init_theme_manager
):
    from PySide6.QtCore import QCoreApplication, QEvent

    from src.gui.widgets.settings_forms import GroupingSettingsForm

    config = {"tag_order": ["Beta", "Alpha"], "mode": "DUPLICATE"}
    form = GroupingSettingsForm(
        [
            {"name": "Alpha", "color": "#123456", "count": 2},
            {"name": "Beta", "color": "#654321", "count": 1},
        ],
        config,
    )
    qtbot.addWidget(form)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert form.draft_config() == config
    assert form.list_widget.itemWidget(form.list_widget.item(0)).tag_name == "Beta"


def test_grouping_rows_fit_their_contents_after_refresh_and_reorder(qtbot, qapp):
    from src.gui.widgets.settings_forms import GroupingSettingsForm

    original = qapp.styleSheet()
    try:
        qapp.setStyleSheet(
            "QListWidget::item { padding: 7px; border-bottom: 2px solid black; }"
        )
        form = GroupingSettingsForm([], None)
        qtbot.addWidget(form)
        form.resize(420, 370)
        form.show()
        form.refresh_tags(
            [
                {"name": "Alpha", "color": "#123456", "count": 2},
                {"name": "Beta", "color": "#654321", "count": 1},
            ],
            None,
        )
        qapp.processEvents()
        for _, widget in form.tag_items.values():
            assert widget.label.height() >= widget.label.sizeHint().height()
        form._move_item(0, 1)
        qapp.processEvents()
        for _, widget in form.tag_items.values():
            assert widget.label.height() >= widget.label.sizeHint().height()
    finally:
        qapp.setStyleSheet(original)


def test_world_name_is_visible_before_snapshot_arrives(settings_coordinator):
    coordinator, _ = settings_coordinator
    assert coordinator.view.scope.itemText(1) == "This World — Test World"


def test_missing_calendar_does_not_create_pending_edit(qtbot, init_theme_manager):
    from src.gui.widgets.settings_forms import CalendarSettingsForm

    form = CalendarSettingsForm(None)
    qtbot.addWidget(form)
    assert form.draft_config() is None
    form.name_edit.setText("New calendar")
    assert form.draft_config()["name"] == "New calendar"


def test_plaintext_is_retained_if_secure_store_cannot_be_read(local, monkeypatch):
    local.settings.setValue("SpellCheck/api_key", "previous")
    monkeypatch.setattr("src.services.secret_store.read_api_key", lambda _: None)
    write = Mock(return_value=True)
    monkeypatch.setattr("src.services.secret_store.set_api_key", write)
    assert local.migrate_credentials()
    assert not write.called
    assert local.settings.value("SpellCheck/api_key") == "previous"


def test_graph_edits_preserve_styles_for_unused_types(qtbot, init_theme_manager):
    from src.gui.widgets.settings_forms import LexiconSettingsForm

    original = {
        "nodes": {
            "Unused": {"custom": "retained"},
            "Character": {"custom": "also retained"},
        },
        "edges": {"unused": {"width": 2}},
    }
    form = LexiconSettingsForm(
        {
            "values": {"world.lexicon": original},
            "entity_types": ["Character"],
            "relation_types": [],
        }
    )
    qtbot.addWidget(form)
    form._node_rows["Character"]["border_width"].setValue(3)
    changed = form.get_lexicon_config()
    assert changed["nodes"]["Unused"] == original["nodes"]["Unused"]
    assert changed["nodes"]["Character"]["custom"] == "also retained"
    assert changed["edges"] == original["edges"]


def test_world_failure_rolls_back_earlier_metadata_writes(db_service):
    SettingsRepository(db_service.require_connection()).ensure_policy({})
    db_service.create_tag("Arc")
    before = world_snapshot(db_service)
    command = ApplyWorldSettingsCommand(
        {"world.theme": "light_mode", "world.tag_colors": {"Arc": "invalid"}},
        {
            "world.theme": before["world.theme"],
            "world.tag_colors": before["world.tag_colors"],
        },
    )
    with pytest.raises(ValueError):
        command.execute(db_service)
    assert world_snapshot(db_service) == before


def test_two_portable_worlds_keep_independent_policy(db_service, tmp_path):
    from src.services.db_service import DatabaseService

    first = SettingsRepository(db_service.require_connection())
    first.ensure_policy({"auto_relations": True, "excluded_attributes": ["private"]})
    second_db = DatabaseService(str(tmp_path / "second.kraken"))
    second_db.connect()
    try:
        second = SettingsRepository(second_db.require_connection())
        second.ensure_policy({})
        assert not world_snapshot(second_db)["world.auto_relations"]
        assert world_snapshot(db_service)["world.excluded_attributes"] == ["private"]
        copy = tmp_path / "portable.kraken"
        import sqlite3

        destination = sqlite3.connect(copy)
        second_db.require_connection().backup(destination)
        destination.close()
    finally:
        second_db.close()
    moved = DatabaseService(str(copy))
    moved.connect()
    try:
        assert not world_snapshot(moved)["world.auto_relations"]
        assert (
            SettingsRepository(moved.require_connection()).policy()["migration"]
            == "product-defaults-v1"
        )
    finally:
        moved.close()


def test_partial_local_failure_message_survives_world_ack(
    settings_coordinator, db_service, monkeypatch
):
    coordinator, submitted = settings_coordinator
    coordinator.view.controls["world.auto_relations"].setChecked(True)
    coordinator.view.controls["secret.openai"].setText("pending")
    monkeypatch.setattr("src.services.secret_store.set_api_key", lambda *args: False)
    coordinator.apply()
    result = submitted[0].execute(db_service)
    result.data["command_id"] = submitted[0].command_id
    coordinator.on_command_finished(result)
    assert "Could not save openai" in coordinator.view.message.text()
    assert coordinator.draft.changes() == {"secret.openai": "pending"}


def test_draft_conflict_clears_when_external_value_returns_to_baseline():
    draft = SettingsDraft()
    draft.replace({"language": "auto"})
    draft.values["language"] = "de-DE"
    draft.merge({"language": "fr-FR"})
    assert draft.conflicts
    draft.merge({"language": "auto"})
    assert not draft.conflicts


def test_dependency_mode_draft_conflict_preserves_user_edit(
    settings_coordinator, local
):
    from src.core.timeline_visibility import DEPENDENCY_VISIBILITY_KEY

    coordinator, _ = settings_coordinator
    view = coordinator.view
    assert view is not None
    control = view.controls[DEPENDENCY_VISIBILITY_KEY]
    assert control.currentData() == "selected"
    control.setCurrentIndex(control.findData("off"))
    coordinator.set_contextual(DEPENDENCY_VISIBILITY_KEY, "trail")
    coordinator._sync()
    assert local.snapshot()[DEPENDENCY_VISIBILITY_KEY] == "trail"
    assert control.currentData() == "off"
    assert coordinator.draft.conflicts[DEPENDENCY_VISIBILITY_KEY] == "trail"
    coordinator.draft.resolve(DEPENDENCY_VISIBILITY_KEY, keep_edit=True)
    assert coordinator.draft.changes()[DEPENDENCY_VISIBILITY_KEY] == "off"


@pytest.mark.real_qt_invoke
def test_settings_endpoint_uses_existing_database_thread(qtbot, tmp_path):
    from PySide6.QtCore import QObject, Qt, QThread, Signal

    from src.commands.registry import get_command_types
    from src.services.settings_snapshot import SettingsSnapshotWorker
    from src.services.worker import DatabaseWorker

    class Requests(QObject):
        initialize = Signal()
        load = Signal(dict)
        cleanup = Signal()

    thread = QThread()
    database = str(tmp_path / "threaded.kraken")
    worker = DatabaseWorker(database, get_command_types())
    worker.moveToThread(thread)
    reads = []

    def provider():
        reads.append(QThread.currentThread())
        return worker.db_service

    endpoint = SettingsSnapshotWorker(provider)
    endpoint.moveToThread(thread)
    requests = Requests()
    queued = Qt.ConnectionType.QueuedConnection
    requests.initialize.connect(worker.initialize_db, queued)
    requests.load.connect(endpoint.load, queued)
    requests.cleanup.connect(worker.cleanup, queued)
    thread.finished.connect(worker.deleteLater)
    thread.finished.connect(endpoint.deleteLater)
    thread.start()
    try:
        with qtbot.waitSignal(worker.initialized, timeout=5000):
            requests.initialize.emit()
        with qtbot.waitSignal(endpoint.loaded, timeout=5000) as response:
            requests.load.emit({"database": database, "token": "current"})
        assert response.args[0]["token"] == "current"
        assert "error" not in response.args[0]
        assert reads == [thread]
    finally:
        with qtbot.waitSignal(worker.cleanup_finished, timeout=5000):
            requests.cleanup.emit()
        thread.quit()
        assert thread.wait(5000)


@pytest.mark.parametrize(
    "key,backend",
    [
        ("ai_embedding_provider", "both"),
        ("ai_st_model", "sentence-transformers"),
        ("ai_lmstudio_base_url", "lmstudio"),
        ("ai_lmstudio_timeout", "lmstudio"),
        ("ai_lmstudio_model", "lmstudio"),
        ("secret.lmstudio", "lmstudio"),
        ("ai_gen_lmstudio_model", None),
        ("ai_summary_prompt", None),
        ("secret.openai", None),
        ("secret.anthropic", None),
        ("secret.google", None),
    ],
)
@pytest.mark.parametrize("provider", ["sentence-transformers", "lmstudio"])
def test_reset_only_active_embedding_backend(key, backend, provider):
    from src.app.settings_composition import _refresh_local_consumers

    window = Mock()
    _refresh_local_consumers(window, {key: "changed"}, provider)
    window.ai_search_manager.refresh_local_ai_settings.assert_called_once_with(
        reset_embeddings=backend in ("both", provider)
    )


def test_failed_embedding_credential_save_does_not_refresh(
    settings_coordinator, monkeypatch
):
    coordinator, _ = settings_coordinator
    saved = []
    coordinator.preferences_changed.connect(saved.append)
    monkeypatch.setattr("src.services.secret_store.set_api_key", lambda *args: False)
    coordinator.set_contextual("secret.lmstudio", "unavailable")
    assert not saved


def test_local_settings_dispatch_in_feature_order(monkeypatch):
    from src.app import settings_composition as composition

    window = Mock()
    monkeypatch.setattr(
        composition, "refresh_open_spell_check_settings", window.spelling
    )
    composition._refresh_local_consumers(
        window,
        {
            "backup_enabled": True,
            "secret.languagetool.api_key": "changed",
            "analysis/editorial_checks": True,
            composition.DEPENDENCY_VISIBILITY_KEY: "trail",
            "timeline/snap_playhead_to_events": False,
            "longform_auto_refresh": True,
        },
    )
    assert window.mock_calls == [
        call.longform_editor.set_refresh_button_visible(False),
        call.timeline.apply_playhead_event_snapping(False),
        call.timeline.set_dependency_visibility("trail", persist=False),
        call.analysis_panel.apply_editorial_checks(True),
        call.spelling(),
        call.backup_coordinator.apply_backup_settings(),
    ]
    window.reset_mock()
    composition._refresh_local_consumers(window, {"secret.openai": "changed"})
    assert window.mock_calls == [
        call.ai_search_manager.refresh_local_ai_settings(reset_embeddings=False)
    ]


def test_description_font_applies_to_open_rich_and_source_editors(
    qtbot, settings_coordinator, local
):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontDatabase, QTextCursor

    from src.app.settings_composition import _refresh_local_consumers
    from src.gui.widgets.wiki_text_edit import WikiTextEdit

    coordinator, _ = settings_coordinator
    rich, source = WikiTextEdit(), WikiTextEdit()
    for editor in (rich, source):
        qtbot.addWidget(editor)
        editor.set_adaptive_width(True)
        editor.resize(340, 280)
        editor.set_wiki_text("**Draft** and [[Aldric]].")
        editor.show()
    source.toggle_view_mode()
    window = SimpleNamespace(
        entity_editor=SimpleNamespace(desc_edit=rich),
        event_editor=SimpleNamespace(desc_edit=source),
        analysis_panel=None,
    )
    coordinator.preferences_changed.connect(
        lambda values: _refresh_local_consumers(window, values)
    )

    cursor = rich.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    rich.setTextCursor(cursor)
    qtbot.keyClicks(rich.editor, " Edit")
    authored = rich.get_wiki_text()
    selection = rich.textCursor()
    selection.movePosition(
        QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, 4
    )
    rich.setTextCursor(selection)

    combo = coordinator.view.controls[DESCRIPTION_FONT_KEY]
    coordinator.open_settings(DESCRIPTION_FONT_KEY, "kraken")
    qtbot.waitUntil(combo.isVisible)
    assert combo.isEnabled() and combo.currentText() == "App default"
    assert combo.focusPolicy() != Qt.FocusPolicy.NoFocus
    combo.setCurrentIndex(combo.findData(DUOSPACE_FONT_CHOICE))
    assert local.snapshot()[DESCRIPTION_FONT_KEY] == ""
    coordinator.apply()
    assert local.snapshot()[DESCRIPTION_FONT_KEY] == DUOSPACE_FONT_CHOICE
    for editor in (rich, source):
        assert editor.document().defaultFont().family() == "iA Writer Duospace"
        formats = editor.document().firstBlock().layout().formats()
        assert formats and all(
            span.format.fontFamilies() == ["iA Writer Duospace"] for span in formats
        )
    assert len(QFontDatabase.styles("iA Writer Duospace")) >= 4
    assert source.get_wiki_text() == "**Draft** and [[Aldric]]."
    assert rich.get_wiki_text() == authored
    assert rich.textCursor().selectedText() == "Edit"
    rich.editor.undo()
    assert rich.get_wiki_text() == "**Draft** and [[Aldric]]."
    rich.editor.redo()
    assert rich.get_wiki_text() == authored

    combo.setCurrentIndex(combo.findData(""))
    coordinator.apply()
    for editor in (rich, source):
        assert editor.document().defaultFont().family() != "iA Writer Duospace"


def test_focus_writing_width_applies_and_persists(settings_coordinator, local, qtbot):
    from src.app.settings_composition import _refresh_local_consumers

    coordinator, _ = settings_coordinator
    window = Mock()
    coordinator.preferences_changed.connect(
        lambda values: _refresh_local_consumers(window, values)
    )
    chooser = coordinator.view.controls[FOCUS_WRITING_WIDTH_KEY]
    fullscreen = coordinator.view.controls[FOCUS_FULLSCREEN_KEY]
    coordinator.open_settings(FOCUS_WRITING_WIDTH_KEY, "kraken")
    qtbot.waitUntil(chooser.isVisible)
    assert [chooser.itemText(i) for i in range(chooser.count())] == [
        "Standard",
        "Wide",
        "Fill pane",
    ]
    assert chooser.currentData() == local.snapshot()[FOCUS_WRITING_WIDTH_KEY] == "wide"
    chooser.setCurrentIndex(chooser.findData("fill_pane"))
    assert not fullscreen.isChecked()
    fullscreen.setChecked(True)
    assert local.snapshot()[FOCUS_WRITING_WIDTH_KEY] == "wide"
    coordinator.apply()
    assert local.snapshot()[FOCUS_WRITING_WIDTH_KEY] == "fill_pane"
    window.ui_manager.focus_writing.set_width.assert_called_once_with("fill_pane")
    assert local.snapshot()[FOCUS_FULLSCREEN_KEY] is True
    assert window.ui_manager.focus_writing.fullscreen is True


@pytest.mark.parametrize("already_blocked", [False, True])
def test_local_snap_and_editorial_apply_without_resaving(
    qtbot, init_theme_manager, already_blocked
):
    from src.gui.utils.settings_navigation import settings_navigation
    from src.gui.widgets.analysis.main_analysis_panel import MainAnalysisPanel
    from src.gui.widgets.timeline import TimelineWidget

    panel = MainAnalysisPanel()
    timeline = TimelineWidget()
    qtbot.addWidget(panel)
    qtbot.addWidget(timeline)
    navigation = settings_navigation()
    save = Mock()
    navigation.contextual_changed.connect(save)
    try:
        for control, apply, key in [
            (
                timeline.chk_snap_playhead_to_events,
                timeline.apply_playhead_event_snapping,
                "timeline/snap_playhead_to_events",
            ),
            (
                panel.editorial_checks,
                panel.apply_editorial_checks,
                "analysis/editorial_checks",
            ),
        ]:
            enabled = not control.isChecked()
            control.blockSignals(already_blocked)
            apply(enabled)
            assert control.isChecked() is enabled
            assert control.signalsBlocked() is already_blocked
            if control is timeline.chk_snap_playhead_to_events:
                assert timeline.view.is_playhead_event_snapping_enabled() is enabled
            save.assert_not_called()
            control.blockSignals(False)
            control.click()
            save.assert_called_once_with(key, not enabled)
            save.reset_mock()
    finally:
        navigation.contextual_changed.disconnect(save)


def test_backup_policy_after_restart(settings_coordinator, local, qtbot, monkeypatch):
    from PySide6.QtCore import Qt

    from src.app.coordinators.backup_coordinator import BackupCoordinator

    monkeypatch.setattr(
        "src.app.coordinators.backup_coordinator.QSettings", lambda *_: local.settings
    )
    coordinator, _ = settings_coordinator
    view = coordinator.view
    view.resize(600, 540)
    view.activateWindow()
    qtbot.waitUntil(view.isActiveWindow)
    view.navigate("backup_auto_save_interval")
    interval = view.controls["backup_auto_save_interval"]
    assert interval.isVisible()
    assert "backup_verify_after" not in view.controls
    interval.setValue(17)
    view.controls["backup_daily_retention"].setValue(3)
    qtbot.keyClick(interval, Qt.Key.Key_Tab)
    assert view.controls["backup_vacuum_before"].hasFocus()
    coordinator.apply()
    policy = BackupCoordinator.saved_config()
    assert policy.auto_save_interval_minutes == 17
    assert policy.daily_retention_count == 3


def test_embedded_ai_form_accepts_creative_edits(qtbot, init_theme_manager):
    """The embedded form skips the dialog constructor but shares its slots."""
    from src.gui.widgets.settings_forms import AISettingsForm

    form = AISettingsForm()
    qtbot.addWidget(form)
    preferences = AIGenerationPreferences(persona="Chronicler", max_tokens=900)

    with qtbot.capture_exceptions() as exceptions:
        form.set_world_preferences(preferences.to_dict())
        form.filter_reasoning_cb.toggle()

    assert not exceptions
    assert form.draft_preferences()["persona"] == "Chronicler"
    assert form.draft_preferences()["max_tokens"] == 900

"""Permissions are set once and survive restarts, worlds and new assistants."""

import json

import pytest
from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtWidgets import QApplication

from src.app.coordinators import mcp_access_controller as module
from src.app.coordinators.mcp_access_controller import KEY, AccessController
from src.core.mcp_access import MAP_OPERATIONS, AccessPolicy, permitted_operations
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.settings_center import SettingsCenter

pytestmark = pytest.mark.ci_fast


class Host(QObject):
    """Stand in for the sharing lifecycle without opening a network port."""

    changed = Signal(dict)

    def __init__(self):
        super().__init__()
        self.state, self.message, self.available = "Off", "", True
        self.access, self.folder, self.starts, self.fail = None, None, 0, False

    def snapshot(self):
        return dict(
            state=self.state,
            message=self.message,
            available=self.available,
            world_name="Northwatch",
            activity=[],
            connections=[],
        )

    def set_access(self, scopes, mode, groups):
        self.access = (tuple(scopes), mode, tuple(groups))

    def set_image_folder(self, folder):
        self.folder = folder

    def enable(self):
        self.starts += 1
        self.message = "failed" if self.fail else ""
        self.state = "Off" if self.fail else "Active"
        self.changed.emit(self.snapshot())

    def stop_sharing(self):
        self.state = "Off"
        self.changed.emit(self.snapshot())


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_START_MS", 10)
    monkeypatch.setattr(module, "_RETRY_MS", 40)
    return QSettings(str(tmp_path / "access.ini"), QSettings.Format.IniFormat)


def test_everything_is_off_until_allowed(qtbot, settings):
    host = Host()
    access = AccessController(host, host, settings)
    qtbot.wait(40)
    assert access.policy == AccessPolicy() and not host.starts
    assert host.access == ((), "read", ())


def test_damaged_settings_grant_nothing(qtbot, settings):
    settings.setValue(KEY, "{broken")
    host = Host()
    assert AccessController(host, host, settings).policy == AccessPolicy()


def test_access_resumes_after_restart_and_world_change(qtbot, settings):
    host = Host()
    access = AccessController(host, host, settings)
    choices = AccessPolicy(True, ("maps",), ("create", "media"))
    access.update(choices.to_dict())
    assert host.starts == 1 and host.access == (
        ("maps",),
        "direct",
        ("create", "media"),
    )

    restarted = Host()
    restarted.available = False
    again = AccessController(restarted, restarted, settings)
    assert again.policy == choices
    qtbot.wait(40)
    assert not restarted.starts
    restarted.available = True
    qtbot.waitUntil(lambda: restarted.state == "Active")

    # A world change ends sharing without the user turning it off.
    restarted.stop_sharing()
    qtbot.waitUntil(lambda: restarted.starts == 2)
    assert restarted.access == (("maps",), "direct", ("create", "media"))


def test_turning_off_stays_off_and_keeps_choices(qtbot, settings):
    host = Host()
    access = AccessController(host, host, settings)
    access.update(AccessPolicy(True, (), ("modify",)).to_dict())
    access.turn_off()
    qtbot.wait(40)
    assert host.state == "Off" and host.starts == 1
    saved = AccessPolicy.from_dict(json.loads(settings.value(KEY)))
    assert not saved.enabled and saved.groups == ("modify",)


def test_failed_start_retries(qtbot, settings):
    host = Host()
    host.fail = True
    access = AccessController(host, host, settings)
    access.update(AccessPolicy(enabled=True).to_dict())
    assert host.starts == 1 and access.snapshot()["message"] == "failed"
    host.fail = False
    qtbot.waitUntil(lambda: host.state == "Active")


@pytest.mark.parametrize("theme,width", [("dark_mode", 520), ("light_mode", 960)])
def test_page_order_and_keyboard_choice(
    qtbot, isolated_theme_manager, settings, theme, width
):
    isolated_theme_manager.set_theme(theme)
    center = SettingsCenter()
    qtbot.addWidget(center)
    form = McpAccessWidget(center)
    center.add_page("kraken", "Integrations", form)
    center.navigate("integrations.mcp")
    host = Host()
    access = AccessController(host, form, settings)
    access.changed.connect(form.render_state)
    form.policy_changed.connect(access.update)
    form.render_state(access.snapshot())
    center.resize(width, 900)
    center.show()
    center.activateWindow()
    order = [
        form.enabled,
        *(form.scope_boxes[k] for k in ("longform", "maps", "attachments")),
        *(form.scope_boxes[k] for k in ("images", "semantic")),
        *(form.group_boxes[k] for k in ("create", "modify", "media", "change_maps")),
        form.review_mode,
        form.choose_folder,
        form.clients,
        form.details,
        form.scope_boxes["generation"],
    ]
    tops = [widget.mapTo(form, widget.rect().topLeft()).y() for widget in order]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    assert all(w.isEnabled() and w.width() <= center.width() for w in order)

    form.group_boxes["media"].setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() == form.group_boxes["media"])
    qtbot.keyClick(form.group_boxes["media"], Qt.Key.Key_Space)
    form.enabled.click()
    assert host.access == ((), "direct", ("media",))
    # Changing maps starts off, and the page says what else it needs.
    assert not form.group_boxes["change_maps"].isChecked()
    form.group_boxes["change_maps"].click()
    assert form.map_hint.isVisibleTo(form)
    form.scope_boxes["maps"].click()
    form.group_boxes["modify"].click()
    assert not form.map_hint.isVisibleTo(form)
    assert "On" in form.status.text() and "Northwatch" in form.status.text()
    form.review_mode.setCurrentIndex(1)
    form.review_mode.activated.emit(1)
    assert host.access[1] == "reviewed"
    # An assistant being connected or refused adds nothing to the page.
    children = len(form.findChildren(QObject))
    host.changed.emit(host.snapshot())
    assert len(form.findChildren(QObject)) == children


def test_settings_from_before_map_changes_do_not_allow_them():
    saved = {
        "enabled": True,
        "scopes": ["maps"],
        "groups": ["create", "modify", "media"],
        "review": False,
    }
    policy = AccessPolicy.from_dict(saved)
    assert policy.groups == ("create", "modify", "media")
    assert not set(MAP_OPERATIONS) & set(
        permitted_operations(policy.groups, policy.scopes)
    )

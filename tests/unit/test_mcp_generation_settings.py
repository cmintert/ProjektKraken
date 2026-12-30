"""Keyboard and state clarity for opt-in generation in composed settings."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.core.mcp_access import AccessPolicy
from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.settings_center import SettingsCenter

pytestmark = pytest.mark.ci_fast


@pytest.mark.parametrize("theme,width", [("dark_mode", 520), ("light_mode", 960)])
def test_experiment_scope_in_composed_settings(
    qtbot, isolated_theme_manager, theme, width
):
    isolated_theme_manager.set_theme(theme)
    center = SettingsCenter()
    qtbot.addWidget(center)
    form = McpAccessWidget(center)
    center.add_page("kraken", "Integrations", form)
    center.navigate("integrations.mcp")
    state = {
        "state": "Active",
        "world_name": "Test",
        "message": "",
        "available": True,
        "activity": [],
        "policy": AccessPolicy(enabled=True).to_dict(),
    }
    form.render_state(state)
    center.resize(width, 850)
    center.show()
    center.activateWindow()
    box = form.scope_boxes["generation"]
    box.setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() == box)
    assert box.isVisibleTo(center) and box.isEnabled()
    with qtbot.waitSignal(form.policy_changed) as signal:
        qtbot.keyClick(box, Qt.Key.Key_Space)
    assert signal.args[0]["scopes"] == ["generation"]
    form.render_state(dict(state, policy=signal.args[0]))
    assert box.isChecked()

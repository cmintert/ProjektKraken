from PySide6.QtWidgets import QPlainTextEdit

from src.gui.widgets.mcp_access_widget import McpAccessWidget


def test_native_revision_disables_stale_apply(qtbot, init_theme_manager):
    form = McpAccessWidget()
    qtbot.addWidget(form)
    form.resize(360, 900)
    form.show()
    review = form.review
    row = dict(
        client="local",
        key="test",
        revision=1,
        outcome="proposed",
        changeset=dict(
            title="Draft",
            operations=[dict(operation="update_entity", id="a", description="Before")],
        ),
    )
    review.render_result(dict(status="OK", data=dict(rows=[row])))
    assert review.apply.isVisible() and review.apply.isEnabled()
    field = review.fields_area.findChild(QPlainTextEdit)
    field.setPlainText("After")
    assert not review.apply.isEnabled()
    with qtbot.waitSignal(review.requested) as signal:
        review.save.click()
    assert signal.args[0]["operations"][0]["description"] == "After"
    assert row["changeset"]["operations"][0]["description"] == "Before"
    assert not review.box.isEnabled()

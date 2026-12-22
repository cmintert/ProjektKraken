from copy import deepcopy

from PySide6.QtCore import QTimer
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


def _proposal(client="local", key="test", revision=1, text="Before"):
    return dict(
        client=client,
        key=key,
        revision=revision,
        outcome="proposed",
        changeset=dict(
            title="Draft",
            operations=[dict(operation="update_entity", id="a", description=text)],
        ),
    )


def test_late_list_preserves_unsaved_revision(qtbot, init_theme_manager):
    form = McpAccessWidget()
    qtbot.addWidget(form)
    review = form.review
    result = dict(status="OK", data=dict(rows=[_proposal()]))
    review.render_result(result)
    with qtbot.waitSignal(review.requested):
        review.notify()
    field = review.fields_area.findChild(QPlainTextEdit)
    delivered = []

    def deliver():
        review.render_result(deepcopy(result))
        delivered.append(True)

    QTimer.singleShot(0, deliver)
    field.setPlainText("Unsaved")
    qtbot.waitUntil(lambda: bool(delivered))
    assert review.fields_area.findChild(QPlainTextEdit).toPlainText() == "Unsaved"
    assert review.save.isEnabled() and not review.apply.isEnabled()
    assert not review.selector.isEnabled()
    review.save.click()
    review.render_result(result)
    review.render_result(dict(native="list", status="TIMEOUT"))
    assert not review.box.isEnabled()
    review.render_result(dict(status="CONFLICT"))
    assert review.save.isEnabled() and not review.selector.isEnabled()
    assert review.ops[0]["description"] == "Unsaved"
    review.discard.click()
    assert review.ops[0]["description"] == "Before"
    assert review.selector.isEnabled()


def test_revised_proposal_stays_selected_after_reorder(qtbot, init_theme_manager):
    form = McpAccessWidget()
    qtbot.addWidget(form)
    review = form.review
    others = [_proposal(client="other"), _proposal(key="other")]
    review.render_result(dict(status="OK", data=dict(rows=[_proposal(), *others])))
    review.fields_area.findChild(QPlainTextEdit).setPlainText("After")
    review.save.click()
    with qtbot.waitSignal(review.requested) as signal:
        review.render_result(
            dict(status="OK", data=dict(outcome="proposed", revision=2))
        )
    assert signal.args[0] == {"native": "list"}
    review.render_result(dict(native="list", status="TIMEOUT"))
    assert not review.box.isEnabled()
    review.refresh.click()
    revised = _proposal(revision=2, text="After")
    review.render_result(dict(status="OK", data=dict(rows=[*others, revised])))
    assert review.refresh.text() == "Review proposals (3)"
    assert review.selector.currentIndex() == 2
    assert review.fields_area.findChild(QPlainTextEdit).toPlainText() == "After"
    with qtbot.waitSignal(review.requested) as signal:
        review.apply.click()
    request = signal.args[0]
    assert (request["client"], request["key"], request["revision"]) == (
        "local",
        "test",
        2,
    )

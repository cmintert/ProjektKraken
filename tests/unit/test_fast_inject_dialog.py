"""Fast Inject values at the dialog and persistence boundaries."""

import pytest

from src.commands.inject_commands import InjectTemplateCommand
from src.core.entities import Entity
from src.core.events import Event
from src.core.fast_inject import FastInjectManager, FastInjectTemplate
from src.gui.dialogs.fast_inject_dialog import FastInjectDialog


def _dialog(qtbot, template):
    dialog = FastInjectDialog([template])
    qtbot.addWidget(dialog)
    dialog.list_widget.setCurrentRow(0)
    return dialog


def _scalars(attrs):
    values = [
        attrs["active"],
        attrs["visible"],
        attrs["offset"],
        attrs["scale"],
        attrs["count"],
        attrs["code"],
        attrs["options"]["locked"],
        attrs["weights"][0],
    ]
    return [(type(value), value) for value in values]


@pytest.mark.parametrize("kind", ["entity", "event"])
def test_unchanged_scalars_round_trip(qtbot, db_service, tmp_path, kind):
    template = FastInjectTemplate(
        name="Defaults",
        attributes={
            "active": False,
            "visible": True,
            "offset": 0.0,
            "scale": 1.25,
            "count": 4,
            "code": "004",
            "options": {"locked": False},
            "weights": [1.25],
        },
    )
    expected = _scalars(template.attributes)
    dialog = _dialog(qtbot, template)
    dialog.btn_apply.click()
    assert dialog.result() == dialog.DialogCode.Accepted
    resolved = _scalars(dialog.selected_template.attributes)

    if kind == "entity":
        target = Entity(name="Example", type="Character")
        db_service.insert_entity(target)
        load = db_service.get_entity
    else:
        target = Event(name="Example", lore_date=1.0)
        db_service.insert_event(target)
        load = db_service.get_event
    command = InjectTemplateCommand(
        target,
        dialog.selected_template,
        FastInjectManager(tmp_path),
        overwrite=dialog.should_overwrite,
        variables=dialog.variable_values,
    )
    assert command.execute(db_service).success
    persisted = _scalars(load(target.id).attributes)
    command.undo(db_service)
    restored = load(target.id)
    assert restored.tags == []
    assert not template.attributes.keys() & restored.attributes.keys()
    assert (resolved, persisted) == (expected, expected)


def test_edits_and_inclusion_keep_existing_rules(qtbot):
    layout = [["count", "code"]]
    template = FastInjectTemplate(
        name="Edits",
        attributes={
            "active": False,
            "scale": 1.25,
            "count": 4,
            "code": 5,
            "omit": True,
            "choice": "{{mode:False|True}}",
            "text": "{{value}}",
            "_sheet_layout": layout,
        },
        tags=[" keep ", "skip"],
    )
    dialog = _dialog(qtbot, template)
    edits = {
        "active": "True",
        "scale": "2.5",
        "count": "007",
        "code": "x",
        "text": "004",
    }
    for _, key, check, widget, _ in dialog._form_widgets:
        if key in edits:
            widget.setText(edits[key])
        elif key == "omit" or (key == "Tag" and widget.text() == "skip"):
            check.setChecked(False)
    dialog.chk_overwrite.setChecked(True)
    dialog.btn_apply.click()
    assert dialog.should_overwrite
    assert dialog.selected_template.tags == ["keep"]
    assert dialog.selected_template.attributes == {
        **edits,
        "count": 7,
        "choice": "False",
        "_sheet_layout": layout,
    }

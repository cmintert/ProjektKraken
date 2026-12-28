"""A creator can judge a proposed map change without reading coordinates."""

from copy import deepcopy

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QLabel, QPlainTextEdit

from src.gui.widgets.mcp_access_widget import McpAccessWidget
from src.gui.widgets.mcp_map_preview import MapChangePreview, describe_shape
from src.gui.workers.map_image_loader import MapImage

pytestmark = pytest.mark.ci_fast


def box(x, y, size=0.2):
    return [
        {"x": x, "y": y},
        {"x": x + size, "y": y},
        {"x": x + size, "y": y + size},
        {"x": x, "y": y + size},
    ]


ISLANDS = {
    "polygons": [
        {"outer": box(0.1, 0.1), "holes": [box(0.15, 0.15, 0.05)]},
        {"outer": box(0.5, 0.5), "holes": []},
    ]
}


def change(**fields):
    return {
        "index": 0,
        "map_id": "m",
        "map_name": "Coast",
        "change": "new_state",
        "summary": "“Realm” changes shape on 5 March 102",
        "feature_id": "f",
        "feature": "Realm",
        "feature_type": "region",
        "before": box(0.1, 0.1),
        "after": ISLANDS,
        "notes": ["2 overlapping parts were combined."],
        "image_path": "",
        **fields,
    }


def row(op=None, **fields):
    return {
        "client": "c",
        "key": "k",
        "revision": 1,
        "outcome": "proposed",
        "blocked": "",
        "maps": {"changes": [change()], "problem": ""},
        "changeset": {
            "title": "Borders",
            "operations": [
                op
                or {
                    "operation": "create_map_state",
                    "temp_id": "s",
                    "feature": {"id": "f", "expected_states_revision": "r"},
                    "geometry": ISLANDS,
                    "timing": {"lore_date": 5.0},
                },
                {"operation": "create_entity", "temp_id": "a", "name": "A"},
            ],
        },
        **fields,
    }


@pytest.fixture
def form(qtbot, init_theme_manager):
    widget = McpAccessWidget()
    qtbot.addWidget(widget)
    widget.show()
    return widget


def shown(review, data):
    review.render_result({"status": "OK", "data": {"rows": [data]}})
    page = review.fields_area.widget()
    return " ".join(label.accessibleName() for label in page.findChildren(QLabel))


def test_review_explains_the_change_without_coordinates(form):
    text = shown(form.review, row())
    assert "Dated change · Coast" in text and "5 March 102" in text
    assert "Before: Region with 1 part" in text
    assert "After: Region with 2 parts and 1 hole" in text
    assert "combined" in text and "0.15" not in text
    # Only the ordinary record has text to edit.
    assert len(form.review.fields_area.findChildren(QPlainTextEdit)) == 1
    assert form.review.apply.isEnabled()


@pytest.mark.parametrize(
    ("fields", "words"),
    [
        ({"blocked": "NOT_ALLOWED_IN_SETTINGS"}, "turn on Change maps"),
        (
            {"maps": {"changes": [change()], "problem": "STALE_OBJECT"}},
            "has changed since",
        ),
        (
            {
                "maps": {
                    "changes": [change(change="unchecked", before=None)],
                    "problem": "STATE_TIME_TAKEN",
                    "explanation": "Another shape already starts then.",
                }
            },
            "Another shape already starts then.",
        ),
    ],
)
def test_unusable_proposal_is_kept_and_explained(form, fields, words):
    text = shown(form.review, row(**fields))
    assert words in text
    assert not form.review.apply.isEnabled() and form.review.reject.isEnabled()


def test_label_is_editable_and_other_removals_keep_their_picture(form):
    op = {
        "operation": "update_map_feature",
        "id": "f",
        "expected_revision": "r",
        "label": "Realm",
        "geometry": ISLANDS,
    }
    shown(form.review, row(op))
    fields = form.review.fields_area.findChildren(QPlainTextEdit)
    assert [field.toPlainText() for field in fields] == ["Realm", "A"]
    form.review._remove(form.review.ops[1])
    assert form.review.fields_area.findChildren(MapChangePreview)


def test_staged_background_arrives_later(form, qtbot, tmp_path):
    path = tmp_path / "new.png"
    Image.new("RGB", (40, 20), "teal").save(path)
    data = row(
        {
            "operation": "create_map",
            "temp_id": "m",
            "name": "New",
            "staged_image_id": "t",
        },
        media={"t": {}},
        maps={
            "changes": [
                change(change="new_map", before=None, after=None, background="t")
            ],
            "problem": "",
        },
    )
    shown(form.review, data)
    assert not form.review.apply.isEnabled()
    form.review.render_result(
        {
            "status": "OK",
            "native": "preview",
            "target": ("c", "k", 1),
            "data": {"previews": {"t": path.read_bytes()}},
        }
    )
    preview = form.review.fields_area.findChild(MapChangePreview)
    qtbot.waitUntil(lambda: preview._background.finished)
    assert preview._background.image.width() == 40 and form.review.apply.isEnabled()


def test_layout_follows_width_and_keyboard_reaches_the_controls(
    qtbot, init_theme_manager
):
    image = MapImage()
    image.load("")
    preview = MapChangePreview(change(), image)
    qtbot.addWidget(preview)
    preview.resize(700, 400)
    preview.show()
    assert preview._panes.direction() == QBoxLayout.Direction.LeftToRight
    preview.resize(240, 700)
    qtbot.waitUntil(
        lambda: preview._panes.direction() == QBoxLayout.Direction.TopToBottom
    )
    near = preview.canvases[0]._area
    preview.activateWindow()
    preview.whole.setFocus()
    qtbot.keyClick(preview.whole, Qt.Key.Key_Space)
    assert preview.canvases[0]._area != near
    assert preview.enlarge.focusPolicy() & Qt.FocusPolicy.TabFocus
    assert all(c.focusPolicy() == Qt.FocusPolicy.NoFocus for c in preview.canvases)


@pytest.mark.parametrize("shape", ["text", [{"x": 1}], {"outer": 3}, 7, [[1, 2]]])
def test_an_unreadable_requested_shape_does_not_break_the_review(form, shape):
    data = row(
        maps={
            "changes": [change(change="unchecked", before=None, after=shape)],
            "problem": "INVALID_GEOMETRY",
        }
    )
    assert "Requested shape" in shown(form.review, deepcopy(data))
    assert describe_shape(shape, "region") == "Nothing to show"

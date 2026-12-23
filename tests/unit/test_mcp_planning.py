import pytest

from src.commands.mcp_planning import prepare
from src.core.entities import Entity
from src.core.mcp_access import McpFailure
from src.services.mcp_baselines import baseline


def batch(*ops):
    return dict(
        world_id="w",
        title="Expedition",
        version=1,
        idempotency_key="one",
        operations=list(ops),
    )


def test_count_depth_and_dependencies_are_bounded(db_service):
    ops = [
        dict(operation="create_entity", temp_id=str(i), name="Writer", type="Person")
        for i in range(51)
    ]
    assert len(prepare(db_service, "w", batch(*ops[:50])).ids) == 50
    for data in [
        batch(*ops),
        dict(batch(ops[0]), dependencies=[{}] * 21),
        dict(batch(ops[0]), confirmation=[[[[[[[]]]]]]]),
    ]:
        with pytest.raises(McpFailure):
            prepare(db_service, "w", data)
    assert not db_service.get_all_entities()


def test_prepare_mixed_batch_and_intervening_edit(db_service):
    db = db_service
    person = Entity(name="Writer", type="Person")
    db.insert_entity(person)
    ref = baseline(db, "w", "entity", person.id)
    data = batch(
        dict(
            operation="create_relation",
            temp_id="r",
            source=ref,
            target=dict(kind="event", temp_id="e"),
            rel_type="joined",
        ),
        dict(operation="create_event", temp_id="e", name="Trip", lore_date=1),
        dict(
            operation="update_entity",
            id=person.id,
            expected_revision=ref["expected_revision"],
            description="Travelled",
        ),
    )
    result = prepare(db, "w", data)
    assert result.timing and result.groups == {"create", "modify"}
    assert not db.get_event(result.ids["e"])
    assert db.get_entity(person.id).description == ""
    db.assign_tag_to_entity(person.id, "changed")
    with pytest.raises(McpFailure, match="CONFLICT"):
        prepare(db, "w", data)


@pytest.mark.parametrize(
    "extra",
    [
        dict(description="[[New]]"),
        dict(attributes={}),
        dict(tags=[""]),
        dict(name=" "),
        dict(lore_date=True),
        dict(lore_duration=-1),
    ],
)
def test_invalid_create(db_service, extra):
    op = dict(operation="create_event", temp_id="e", name="Trip", lore_date=1)
    with pytest.raises(McpFailure):
        prepare(db_service, "w", batch(op | extra))

"""The one merge door: the newest reading wins, its card keeps a richer one of the moment.

ADR-022 amendment 2026-12-04. A production turn drew two place cards without
their photo: a narrower reading of each place replaced the richer one under the
same id. The door keeps the newest reading as the item (model, proofs) and lets
its card draw the richer reading — only for a strictly wider declared coverage,
in the same turn and the same clean effect epoch, and never field by field.
"""

import json
from copy import deepcopy

import pytest

from src.domains.agents.data_registry.card_payload import card_payload, card_reading_of
from src.domains.agents.data_registry.merge import (
    merge_registry_items,
    merge_registry_items_into,
    settle_registry_item,
)
from src.domains.agents.data_registry.models import (
    CardReading,
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.agents.data_registry.state import merge_registry

pytestmark = pytest.mark.unit

ITEM_ID = "place_abc123"
WIDE = ["displayName", "location", "photos", "rating", "regularOpeningHours"]
NARROW = ["displayName", "location", "photos"]
SIDEWAYS = ["displayName", "location", "websiteUri"]


def _reading(
    coverage: list[str] | None,
    payload: dict[str, object],
    *,
    turn: int | None = 3,
    epoch: str | None = "origin",
    display: dict[str, object] | None = None,
) -> RegistryItem:
    return RegistryItem(
        id=ITEM_ID,
        type=RegistryItemType.PLACE,
        payload=payload,
        meta=RegistryItemMeta(
            source="google_places",
            domain="places",
            turn_id=turn,
            coverage=coverage,
            read_epoch=epoch,
            display=display or {},
        ),
    )


def _rich(**kwargs: object) -> RegistryItem:
    return _reading(
        WIDE,
        {"name": "Riverside", "rating": 4.5, "business_status": "CLOSED_TEMPORARILY"},
        display={"photo_gallery": [{"url": "/photo/one"}]},
        **kwargs,  # type: ignore[arg-type]
    )


def _narrow(**kwargs: object) -> RegistryItem:
    return _reading(NARROW, {"name": "Riverside", "distance": "1 km"}, **kwargs)  # type: ignore[arg-type]


def _settled(current: object, incoming: object) -> object:
    return merge_registry_items({ITEM_ID: current}, {ITEM_ID: incoming})[ITEM_ID]


def test_a_narrower_reading_becomes_the_item_and_its_card_draws_the_richer_one() -> None:
    rich, narrow = _rich(), _narrow()

    settled = _settled(rich, narrow)

    assert isinstance(settled, RegistryItem)
    # The model and the proofs read the newest reading, untouched.
    assert settled.payload == narrow.payload
    assert settled.meta.coverage == narrow.meta.coverage
    # The card draws the richer reading WHOLE: payload and display, nothing mixed.
    assert card_payload(settled) == {**rich.payload, **rich.meta.display}
    assert "distance" not in (card_payload(settled) or {})


def test_the_inputs_are_never_mutated() -> None:
    rich, narrow = _rich(), _narrow()
    before = (deepcopy(rich.model_dump()), deepcopy(narrow.model_dump()))

    settled = _settled(rich, narrow)
    reading = card_reading_of(settled)
    assert reading is not None
    reading.view["rating"] = 0

    assert (rich.model_dump(), narrow.model_dump()) == before


@pytest.mark.parametrize(
    "incoming_coverage",
    [WIDE, [*WIDE, "reviews"], SIDEWAYS],
    ids=["equal", "wider", "incomparable"],
)
def test_a_reading_as_wide_or_not_comparable_stands_whole(incoming_coverage: list[str]) -> None:
    incoming = _reading(incoming_coverage, {"name": "Riverside", "rating": 4.6})

    settled = _settled(_rich(), incoming)

    assert settled is incoming
    assert card_payload(settled) == incoming.payload


@pytest.mark.parametrize(
    "current,incoming",
    [
        (_rich(turn=2), _narrow(turn=3)),
        (_rich(turn=None), _narrow(turn=None)),
        (_rich(epoch="2026-12-04T18:02:00+00:00"), _narrow(epoch="2026-12-04T18:02:09+00:00")),
        (_rich(epoch=None), _narrow(epoch=None)),
        (_rich(epoch="origin"), _narrow(epoch=None)),
        (_reading(None, {"name": "Riverside", "rating": 4.5}), _narrow()),
        (_rich(), _reading(None, {"name": "Riverside"})),
    ],
    ids=[
        "another-turn",
        "unstamped-turn",
        "an-effect-between",
        "unclean-readings",
        "unclean-newer-reading",
        "undeclared-older",
        "undeclared-newer",
    ],
)
def test_without_every_filed_fact_the_newest_reading_stands_whole(
    current: RegistryItem, incoming: RegistryItem
) -> None:
    settled = _settled(current, incoming)

    assert settled is incoming
    assert card_reading_of(settled) is None


def test_the_richest_reading_of_the_moment_survives_a_chain_of_narrower_ones() -> None:
    rich = _rich()
    narrower = _reading(["displayName", "location"], {"name": "Riverside"})

    second = _settled(rich, _narrow())
    third = _settled(second, narrower)

    assert card_payload(third) == {**rich.payload, **rich.meta.display}
    # A reading at least as wide as the kept one takes the card back.
    fourth = _reading(WIDE, {"name": "Riverside", "rating": 4.7})
    assert _settled(third, fourth) is fourth


def test_the_dumped_shapes_settle_alike_and_round_trip() -> None:
    rich = _rich().model_dump(mode="json")
    narrow = _narrow().model_dump(mode="json")

    settled = _settled(rich, narrow)

    assert isinstance(settled, dict)
    assert settled["payload"] == narrow["payload"]
    assert card_payload(settled) == {**rich["payload"], **rich["meta"]["display"]}
    # Object and dump hold the same reading, and survive a JSON round trip.
    as_object = _settled(_rich(), _narrow())
    restored = RegistryItem.model_validate(json.loads(json.dumps(settled)))
    assert card_payload(restored) == card_payload(as_object) == card_payload(settled)
    assert restored.meta.card_reading == CardReading.model_validate(settled["meta"]["card_reading"])


def test_mixed_shapes_meet_through_the_door() -> None:
    rich = _rich()
    narrow = _narrow().model_dump(mode="json")

    settled = settle_registry_item(rich, narrow)

    assert isinstance(settled, dict)
    assert card_payload(settled) == {**rich.payload, **rich.meta.display}


def test_an_accumulator_settles_in_place() -> None:
    target: dict[str, object] = {ITEM_ID: _rich(), "place_other": _narrow()}
    held = target

    merge_registry_items_into(target, {ITEM_ID: _narrow()})

    assert target is held
    assert card_payload(target[ITEM_ID]) == {**_rich().payload, **_rich().meta.display}


def test_a_malformed_kept_reading_is_ignored_by_the_card() -> None:
    item = _narrow().model_dump(mode="json")
    item["meta"]["card_reading"] = {"coverage": "photos", "view": []}

    assert card_reading_of(item) is None
    assert card_payload(item) == item["payload"]


def test_the_state_reducer_is_the_door(monkeypatch: pytest.MonkeyPatch) -> None:
    rich, narrow = _rich(), _narrow()

    merged = merge_registry({ITEM_ID: rich}, {ITEM_ID: narrow})

    assert merged[ITEM_ID].payload == narrow.payload
    assert card_payload(merged[ITEM_ID]) == {**rich.payload, **rich.meta.display}


def test_new_ids_keep_their_order_after_the_held_ones() -> None:
    merged = merge_registry_items({"a": _rich(), "b": _narrow()}, {"c": _narrow(), "a": _narrow()})

    assert list(merged) == ["a", "b", "c"]


def test_a_kept_reading_survives_the_checkpoint_serializer() -> None:
    """The checkpointed registry holds RegistryItem objects: the new meta fields
    must come back typed through the real serializer and its allowlist."""
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    from src.domains.conversations.checkpointer import _CHECKPOINT_ALLOWED_MODULES

    serde = JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_ALLOWED_MODULES)
    settled = _settled(_rich(), _narrow())
    assert isinstance(settled, RegistryItem)

    restored = serde.loads_typed(serde.dumps_typed({ITEM_ID: settled}))[ITEM_ID]

    assert isinstance(restored, RegistryItem)
    assert restored.meta.coverage == settled.meta.coverage
    assert restored.meta.read_epoch == settled.meta.read_epoch
    assert restored.meta.card_reading == settled.meta.card_reading
    assert card_payload(restored) == card_payload(settled)

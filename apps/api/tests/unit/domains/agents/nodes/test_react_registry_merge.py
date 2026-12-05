"""A ReAct batch settles its readings through the one merge door, whatever their order.

Production turn of 2026-12-04: the model listed a narrower search and a details
lookup of the same places in ONE batch; the card a place drew depended on the
order of the two calls. Parallel calls run under separate proof clocks, so a
batch that also admitted an effect withdraws its readings' epochs: none of its
cards stands in for another reading (ADR-022 amendment 2026-12-04).
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import ToolCall

from src.domains.agents.constants import STATE_KEY_CURRENT_TURN_ID
from src.domains.agents.data_registry.card_payload import card_payload, card_reading_of
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes import react_execution

pytestmark = pytest.mark.unit

ITEM_ID = "place_abc123"
TURN = 7
WIDE = ["displayName", "location", "photos", "rating", "regularOpeningHours", "reviews"]
NARROW = ["displayName", "location", "photos"]
TOOL = "fake_read_tool"


def _reading(coverage: list[str], payload: dict[str, object], *, epoch: str | None) -> RegistryItem:
    return RegistryItem(
        id=ITEM_ID,
        type=RegistryItemType.PLACE,
        payload=payload,
        meta=RegistryItemMeta(
            source="google_places",
            domain="places",
            tool_name=TOOL,
            coverage=coverage,
            read_epoch=epoch,
            display={"photo_gallery": [{"url": "/photo/one"}]} if coverage == WIDE else {},
        ),
    )


def _details(epoch: str | None = "origin") -> RegistryItem:
    return _reading(WIDE, {"name": "Riverside", "rating": 4.5}, epoch=epoch)


def _narrow(epoch: str | None = "origin") -> RegistryItem:
    return _reading(NARROW, {"name": "Riverside", "distance": "1 km"}, epoch=epoch)


def _call(call_id: str) -> ToolCall:
    return ToolCall(name=TOOL, args={}, id=call_id)


def _update(call_id: str, item: RegistryItem | None, *, effect: bool = False) -> dict[str, object]:
    update: dict[str, object] = {
        "messages": [ToolMessage(content="ok", tool_call_id=call_id, name=TOOL)],
    }
    if item is not None:
        update["registry"] = {ITEM_ID: item}
    if effect:
        update["semantic_source_valid_after"] = "2026-12-04T18:02:09.123456+00:00"
    return update


def _state(held: dict[str, object] | None = None) -> MessagesState:
    state: dict[str, object] = {
        "messages": [],
        STATE_KEY_CURRENT_TURN_ID: TURN,
        "current_turn_registry": held or {},
    }
    return state  # type: ignore[return-value]


def _settle(updates: list[Mapping[str, object]], state: MessagesState) -> dict[str, object]:
    calls = [_call(f"c{index}") for index in range(len(updates))]
    request = AIMessage(content="", tool_calls=calls)
    return react_execution._merge(calls, updates, request, state)


def _card(result: dict[str, object]) -> dict[str, object] | None:
    held = result["current_turn_registry"]
    assert isinstance(held, dict)
    return card_payload(held[ITEM_ID])


DETAILS_CARD = {"name": "Riverside", "rating": 4.5, "photo_gallery": [{"url": "/photo/one"}]}


@pytest.mark.parametrize("order", ["details-first", "narrow-first"])
def test_the_card_draws_the_richer_reading_whatever_the_call_order(order: str) -> None:
    readings = [_details(), _narrow()] if order == "details-first" else [_narrow(), _details()]

    result = _settle([_update("c0", readings[0]), _update("c1", readings[1])], _state())

    assert _card(result) == DETAILS_CARD
    registry = result["registry"]
    assert isinstance(registry, dict)
    # Dated by the turn before any merge (ADR-367), in both registries.
    assert registry[ITEM_ID].meta.turn_id == TURN
    assert card_payload(registry[ITEM_ID]) == DETAILS_CARD


def test_the_newest_reading_stays_the_item_the_model_reads() -> None:
    result = _settle([_update("c0", _details()), _update("c1", _narrow())], _state())

    held = result["current_turn_registry"]
    assert isinstance(held, dict)
    assert held[ITEM_ID].payload == _narrow().payload


def test_a_batch_that_admitted_an_effect_keeps_no_older_card() -> None:
    result = _settle(
        [_update("c0", _details()), _update("c1", _narrow()), _update("c2", None, effect=True)],
        _state(),
    )

    held = result["current_turn_registry"]
    assert isinstance(held, dict)
    assert card_reading_of(held[ITEM_ID]) is None
    assert held[ITEM_ID].meta.read_epoch is None
    assert _card(result) == _narrow().payload


def test_a_later_iteration_of_the_same_epoch_keeps_the_card() -> None:
    first = _settle([_update("c0", _details())], _state())

    second = _settle([_update("c1", _narrow())], _state(first["current_turn_registry"]))  # type: ignore[arg-type]

    assert _card(second) == DETAILS_CARD


def test_a_later_iteration_after_an_effect_shows_what_it_read() -> None:
    first = _settle([_update("c0", _details(epoch="origin"))], _state())

    after_effect = _narrow(epoch="2026-12-04T18:02:09.123456+00:00")
    second = _settle([_update("c1", after_effect)], _state(first["current_turn_registry"]))  # type: ignore[arg-type]

    assert _card(second) == after_effect.payload

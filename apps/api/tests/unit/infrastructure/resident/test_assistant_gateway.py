"""The port the resident's domain reaches a turn through: installed at boot, or nothing."""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.infrastructure.resident.assistant_gateway import (
    CardAction,
    ResidentTurn,
    TurnOutcome,
    TurnReading,
    configure_resident_gateway,
    get_resident_gateway,
)
from tests.helpers.resident_door import gateway_of

pytestmark = pytest.mark.unit


def test_a_session_cannot_fall_back_to_an_uninstalled_door() -> None:
    previous = configure_resident_gateway(None)
    try:
        with pytest.raises(RuntimeError, match="not initialized"):
            get_resident_gateway()
    finally:
        configure_resident_gateway(previous)


def test_the_installed_door_is_the_one_handed_back() -> None:
    gateway = gateway_of(object())
    previous = configure_resident_gateway(gateway)
    try:
        assert get_resident_gateway() is gateway
        # Installing hands back what was there: a shutdown restores it, a test too.
        assert configure_resident_gateway(None) is gateway
    finally:
        configure_resident_gateway(previous)


def test_a_reading_of_nothing_ran_says_so_by_default() -> None:
    reading = TurnReading(TurnOutcome.BUSY)

    assert (reading.text, reading.card, reading.run_id, reading.error_code, reading.ran) == (
        "",
        None,
        None,
        None,
        False,
    )


def test_a_card_takes_four_answers_and_no_other() -> None:
    # The wire knows more (a standing grant, a narrowed confirmation): none leaves this door.
    assert {action.value for action in CardAction} == {"confirm", "cancel", "edit", "select"}


def test_a_turn_names_the_main_discussion_by_naming_none() -> None:
    turn = ResidentTurn(user_id=uuid4(), session_id=uuid4(), discussion=None, text="bonjour")

    assert turn.answer is None

"""Free situations and attitude choices remain explicit bounded rehearsal data."""

import pytest
from pydantic import ValidationError

from src.core.constants import TRAINING_CONTEXT_MAX_CHARS
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.theatre import assert_scenario_completeness, messages_for
from tests.helpers.training_calls import instructions, read_by

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("resistance", ["benevolent", "hostile"])
def test_custom_situation_and_new_attitudes_reach_actor_as_data(resistance: str) -> None:
    preparation = Preparation.model_validate(
        {
            "title": "Rehearse",
            "goal": "Explain my choice",
            "scenario": "custom",
            "situation": "A neighbour asks to share a parking space.",
            "resistance": resistance,
        }
    )
    assert_scenario_completeness()
    messages = messages_for("actor", AttemptContent(preparation=preparation), "en")
    system, human = (str(message.content) for message in messages)
    read = read_by([system, human])["preparation"]
    assert read["situation"] == preparation.situation
    assert preparation.situation not in instructions(system) + instructions(human)
    assert read["resistance"] == resistance


@pytest.mark.parametrize("situation", ["", "  ", "x" * (TRAINING_CONTEXT_MAX_CHARS + 1)])
def test_custom_situation_requires_nonempty_bounded_words(situation: str) -> None:
    with pytest.raises(ValidationError):
        Preparation(title="Rehearse", goal="Explain", scenario="custom", situation=situation)

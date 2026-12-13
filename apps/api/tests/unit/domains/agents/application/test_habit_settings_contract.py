"""A habit preference is strict and complete; it never asks, so it draws no card (ADR-410)."""

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.cards.registry import OPERATION_VIEWS
from src.domains.agents.application.confirmation_policy import never_requires_confirmation
from src.domains.agents.application.habit_settings_schemas import (
    HabitSettingField,
    HabitSettingsPatch,
)
from src.domains.agents.application.habit_spec import HABIT_SETTINGS_OPERATION
from src.domains.agents.application.prompts import build_application_edit_prompt
from src.domains.habits.schemas import HabitsSettingsUpdate

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"habits_enabled": "false"},
        {"habits_enabled": 0},
        {"habits_enabled": None},
        {"habits_enabled": False, "actor_id": str(uuid4())},
        {"habits_enabled": False, "recompute": True},
    ],
)
def test_learning_preference_refuses_ambiguous_or_structural_input(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        HabitSettingsPatch.model_validate(payload)


def test_learning_preference_applies_without_a_card_and_its_editor_covers_the_scope() -> None:
    """Every habit setting is reversible: no request asks, so none draws a card (ADR-410)."""
    operation = HABIT_SETTINGS_OPERATION.operation_id
    assert never_requires_confirmation(operation, HabitSettingsPatch.model_fields)
    assert operation not in OPERATION_VIEWS
    patch = HabitSettingsPatch(habits_enabled=False)
    draft = build_action_content(
        uuid4(),
        HABIT_SETTINGS_OPERATION,
        patch,
        {"habits_enabled": True},
        {"habits_enabled": False},
    )
    prompt = build_application_edit_prompt(draft.model_dump(mode="json"), "Keep learning enabled")
    assert json.loads(prompt[1]["content"])["intent"] == {"habits_enabled": False}
    assert (
        {field.value for field in HabitSettingField}
        == set(HabitsSettingsUpdate.model_fields)
        == set(HabitSettingsPatch.model_fields)
    )

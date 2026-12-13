"""A parameter's value written flat is read as the typed value it spells (ADR-184).

Measured 2026-12-07 on the Initiative bench (deepseek-flash, 6 of 16 calls): the model
writes ``{"name": "location", "value": "Lyon", "value_type": "string"}`` — the typed
value's two fields flattened into the item — and the strict schema refused the whole
decision. An item can only mean one value: the repair is mechanical, and what the item
says is never changed.
"""

import pytest
from pydantic import ValidationError

from src.domains.agents.nodes.initiative_schemas import InitiativeDecision
from src.domains.agents.orchestration.plan_schemas import (
    ParameterItem,
    ParameterValue,
    parameters_to_dict,
)

pytestmark = pytest.mark.unit


def test_the_measured_flat_value_is_the_typed_value() -> None:
    item = ParameterItem.model_validate(
        {"name": "location", "value": "Lyon", "value_type": "string"}
    )
    assert item.value == ParameterValue(string_value="Lyon", value_type="string")


@pytest.mark.parametrize(
    ("flat", "expected"),
    [
        ({"value": 1, "value_type": "number"}, 1),
        ({"value": 2.5, "value_type": "number"}, 2.5),
        ({"value": True, "value_type": "boolean"}, True),
        ({"value": False, "value_type": "boolean"}, False),
        ({"value": ["a", "b"], "value_type": "json"}, ["a", "b"]),
        ({"value": {"k": "v"}, "value_type": "json"}, {"k": "v"}),
        ({"value": None, "value_type": "null"}, None),
    ],
)
def test_every_type_written_flat_reads_back_as_written(
    flat: dict[str, object], expected: object
) -> None:
    item = ParameterItem.model_validate({"name": "p", **flat})
    assert parameters_to_dict([item]) == {"p": expected}


@pytest.mark.parametrize(
    ("value", "expected_type"),
    [("abc", "string"), (3, "number"), (False, "boolean"), (None, "null"), ([1, 2], "json")],
)
def test_a_flat_value_without_its_type_takes_the_type_json_gives_it(
    value: object, expected_type: str
) -> None:
    item = ParameterItem.model_validate({"name": "p", "value": value})
    assert item.value.value_type == expected_type
    assert parameters_to_dict([item]) == {"p": value}


def test_the_typed_fields_written_without_their_value_wrapper_are_nested() -> None:
    item = ParameterItem.model_validate(
        {"name": "q", "string_value": "abc", "value_type": "string"}
    )
    assert item.value == ParameterValue(string_value="abc", value_type="string")


def test_the_declared_shape_is_left_untouched() -> None:
    declared = {"name": "q", "value": {"string_value": "abc", "value_type": "string"}}
    assert ParameterItem.model_validate(declared).value == ParameterValue(
        string_value="abc", value_type="string"
    )


def test_a_typed_value_beside_flat_fields_is_ambiguous_and_still_refused() -> None:
    """Two spellings of one value: which one the model meant could not be told."""
    with pytest.raises(ValidationError):
        ParameterItem.model_validate(
            {
                "name": "q",
                "value": {"string_value": "a", "value_type": "string"},
                "value_type": "json",
            }
        )


def test_the_measured_decision_validates_once_its_parameters_are_read() -> None:
    decision = InitiativeDecision.model_validate(
        {
            "analysis": "Un rendez-vous demain à Lyon.",
            "should_act": True,
            "reasoning": "Le trajet et la météo à l'heure du rendez-vous.",
            "actions": [
                {
                    "tool_name": "get_weather_forecast_tool",
                    "parameters": [
                        {
                            "name": "location",
                            "value": "3 Place Bellecour, Lyon",
                            "value_type": "string",
                        },
                        {
                            "name": "date",
                            "value": "2026-12-08T10:00:00+01:00",
                            "value_type": "string",
                        },
                    ],
                    "rationale": "La météo à l'heure du rendez-vous.",
                }
            ],
            "suggestion": None,
            "followup_suggestions": [],
            "motivation": None,
        }
    )
    assert parameters_to_dict(decision.actions[0].parameters) == {
        "location": "3 Place Bellecour, Lyon",
        "date": "2026-12-08T10:00:00+01:00",
    }

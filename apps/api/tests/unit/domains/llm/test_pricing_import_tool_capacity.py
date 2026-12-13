"""The workbook edits how many tools a model takes like any capability (ADR-404).

An emptied ceiling means "no known ceiling", which a null cannot carry: the service
builds its change-set with ``exclude_none``. The import sends the intent instead, as it
does for an emptied cached price or image rate.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.llm.pricing_change_plan import ChangeAction, FieldChange, ModelChange
from src.domains.llm.pricing_import_service import _build_create, _build_update

pytestmark = pytest.mark.unit

_ROW: dict[str, Any] = {
    "provider": "openai",
    "model_name": "gpt-x",
    "kind": "chat",
    "max_input_tokens": 1000,
    "max_output_tokens": 100,
    "supports_tools": True,
    "supports_structured_output": True,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": False,
    "supports_temperature": True,
    "supports_top_p": True,
    "supports_frequency_penalty": True,
    "supports_presence_penalty": True,
    "is_reasoning_model": False,
    "pricing_unit": "per_1m_tokens",
    "input_unit_price": "1.0",
    "output_unit_price": "2.0",
    "time_slots_mode": "flat",
}


def _update(*fields: str, **values: Any) -> dict[str, Any]:
    change = ModelChange(
        "gpt-x", ChangeAction.UPDATE, tuple(FieldChange(field, "a", "b") for field in fields)
    )
    payload = _build_update(change, {**_ROW, **values}, ())
    assert payload is not None
    return payload.model_dump(exclude_unset=True, exclude_none=True)


def test_a_new_ceiling_travels_as_a_value() -> None:
    assert _update("max_tools", max_tools=128) == {"max_tools": 128}


def test_an_emptied_ceiling_travels_as_the_clearing_intent() -> None:
    assert _update("max_tools", max_tools=None) == {"clear_max_tools": True}


def test_the_deferral_flag_travels_both_ways() -> None:
    assert _update("supports_deferred_tools", supports_deferred_tools=True) == {
        "supports_deferred_tools": True
    }
    assert _update("supports_deferred_tools", supports_deferred_tools=False) == {
        "supports_deferred_tools": False
    }


def test_a_created_row_carries_both_cells() -> None:
    payload = _build_create({**_ROW, "supports_deferred_tools": True, "max_tools": 128}, ())

    assert (payload.supports_deferred_tools, payload.max_tools) == (True, 128)


def test_a_created_row_with_empty_cells_takes_the_defaults() -> None:
    payload = _build_create({**_ROW, "supports_deferred_tools": None, "max_tools": None}, ())

    assert (payload.supports_deferred_tools, payload.max_tools) == (False, None)

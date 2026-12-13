"""An emptied workbook cell reaches the service as the clearing intent its field reserves.

The service builds its change-set with ``exclude_none``, so a null cannot say "clear
this": each clearable field has a flag, and the import sends the flag instead. These
pin that translation at the builder, field by field; the database round trips live in
``tests/integration/domains/llm/test_pricing_import_service.py``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from src.domains.llm.pricing_change_plan import ChangeAction, FieldChange, ModelChange
from src.domains.llm.pricing_import_service import _build_update

pytestmark = pytest.mark.unit

_ROW: dict[str, Any] = {
    "provider": "openai",
    "model_name": "gpt-x",
    "kind": "chat",
    "pricing_unit": "per_1m_tokens",
    "input_unit_price": "1.0",
    "output_unit_price": "2.0",
    "time_slots_mode": "flat",
}


def _payload(fields: tuple[str, ...], **values: Any) -> dict[str, Any] | None:
    change = ModelChange(
        "gpt-x", ChangeAction.UPDATE, tuple(FieldChange(field, "a", "b") for field in fields)
    )
    update = _build_update(change, {**_ROW, **values}, ())
    return None if update is None else update.model_dump(exclude_unset=True, exclude_none=True)


@pytest.mark.parametrize(
    ("field", "flag"),
    [
        ("cached_input_unit_price", "clear_cached_input_price"),
        ("video_input_unit_price", "clear_video_price"),
        ("max_tools", "clear_max_tools"),
    ],
)
def test_an_emptied_cell_travels_as_its_clearing_flag(field: str, flag: str) -> None:
    assert _payload((field,), **{field: None}) == {flag: True}


def test_both_audio_cells_emptied_clear_the_pair() -> None:
    assert _payload(
        ("audio_input_unit_price", "audio_output_unit_price"),
        audio_input_unit_price=None,
        audio_output_unit_price=None,
    ) == {"clear_audio_prices": True}


def test_one_audio_cell_emptied_alone_clears_nothing() -> None:
    # The service refuses the half pair; the import never fakes a clearing for it.
    assert (
        _payload(
            ("audio_input_unit_price",),
            audio_input_unit_price=None,
            audio_output_unit_price=Decimal("12"),
        )
        is None
    )


def test_a_filled_cell_travels_as_its_value_without_a_flag() -> None:
    assert _payload(("cached_input_unit_price",), cached_input_unit_price=Decimal("0.5")) == {
        "cached_input_unit_price": Decimal("0.5")
    }


def test_an_empty_cell_the_plan_did_not_flag_clears_nothing() -> None:
    assert _payload(
        ("input_unit_price",),
        input_unit_price=Decimal("3"),
        cached_input_unit_price=None,
        video_input_unit_price=None,
        max_tools=None,
    ) == {"input_unit_price": Decimal("3")}

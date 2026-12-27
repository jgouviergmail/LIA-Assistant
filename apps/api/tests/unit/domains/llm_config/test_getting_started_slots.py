"""The getting started guide's tables of model slots are the code's defaults.

They tell whoever installs LIA what every slot runs on before anything is configured, and
they are kept by hand: compared on 2026-12-25, every value was right and the two newest
slots were missing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.domains.llm.models import LLMModelKindEnum
from src.domains.llm_config.constants import LLM_DEFAULTS, LLM_TYPES_REGISTRY

pytestmark = pytest.mark.unit

_GUIDE = Path(__file__).resolve().parents[6] / "docs/GETTING_STARTED.md"
#: A row of the tables: the slot, its provider, its model, then the three parameters.
_ROW = re.compile(
    r"^\| `(\w+)` \| ([^|]+) \| `([^|]+)` \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$", re.MULTILINE
)
#: What the guide writes for a parameter the slot does not have.
_NOTHING = "—"
#: The one slot whose output budget is a setting, which the guide says in its introduction.
_BUDGET_FROM_SETTINGS = {"writing_assist": "env"}


def _rows_of(guide: str) -> dict[str, tuple[str, ...]]:
    return {
        slot: (provider.lower().replace(" ", ""), *cells)
        for slot, provider, *cells in _ROW.findall(guide)
    }


def _row_wanted(slot: str) -> tuple[str, ...]:
    config = LLM_DEFAULTS[slot]
    if LLM_TYPES_REGISTRY[slot].required_kind is not LLMModelKindEnum.chat:
        return (config.provider, config.model, _NOTHING, _NOTHING, _NOTHING)
    budget = f"{config.max_tokens:,}".replace(",", " ")
    return (
        config.provider,
        config.model,
        str(config.temperature),
        _BUDGET_FROM_SETTINGS.get(slot, budget),
        config.reasoning_effort.level if config.reasoning_effort else _NOTHING,
    )


def test_the_guide_says_what_each_slot_of_a_fresh_install_runs_on() -> None:
    wanted = {
        slot: _row_wanted(slot)
        for slot, meta in LLM_TYPES_REGISTRY.items()
        # A native decision usage carries no model parameter: the guide leaves them out.
        if meta.required_kind is not LLMModelKindEnum.decision
    }

    assert _rows_of(_GUIDE.read_text(encoding="utf-8")) == wanted

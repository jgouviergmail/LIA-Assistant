"""The power tier is declared per slot and never follows the configured model (owner, 2026-12-05).

The admin screen tints each slot's card by the weight of the model the slot NEEDS: green
for low, blue for medium, red for high, no tint for a slot the owner's table does not
classify. The tier was recalibrated on 2026-12-05 from production's configuration, which the
owner holds representative; an administrator pointing a slot at another model changes
nothing about its colour.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domains.llm.models import LLMModelKindEnum
from src.domains.llm_config.constants import LLM_TYPES_REGISTRY, POWER_TIERS
from src.domains.llm_config.models import LLMConfigOverride
from src.domains.llm_config.service import LLMConfigService
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def test_every_declared_tier_is_one_of_the_three() -> None:
    declared = {slot: meta.power_tier for slot, meta in LLM_TYPES_REGISTRY.items()}
    assert set(declared.values()) <= {None, *POWER_TIERS}, declared
    assert {tier for tier in declared.values() if tier} == set(POWER_TIERS)


def test_decisions_voices_and_images_carry_no_tier() -> None:
    for slot, meta in LLM_TYPES_REGISTRY.items():
        if meta.required_kind is not LLMModelKindEnum.chat:
            assert meta.power_tier is None, slot


async def test_the_tier_does_not_follow_the_configured_model() -> None:
    """A slot pointed at another provider, model and effort keeps the colour it declares."""
    row = LLMConfigOverride(
        llm_type="subagent",
        provider="anthropic",
        model="claude-haiku-5-5",
        reasoning_effort={"level": "none", "budget_tokens": None, "exclude_from_output": True},
    )
    db = AsyncMock()
    single = MagicMock()
    single.scalar_one_or_none.return_value = row
    listing = MagicMock()
    listing.scalars.return_value.all.return_value = [row]
    service = LLMConfigService(db)

    db.execute = AsyncMock(return_value=single)
    one = await service.get_config("subagent")
    db.execute = AsyncMock(return_value=listing)
    every = {config.llm_type: config for config in await service.get_all_configs()}

    declared = LLM_TYPES_REGISTRY["subagent"].power_tier
    assert declared is not None
    assert one.info.power_tier == declared
    assert every["subagent"].info.power_tier == declared
    for config in every.values():
        assert config.info.power_tier == LLM_TYPES_REGISTRY[config.llm_type].power_tier


def test_the_web_vocabulary_is_the_api_one() -> None:
    """The card maps each tier to a tint: a tier known on one side only is never drawn."""
    path = Path(repo_root_or_skip()).joinpath("apps", "web", "src", "types", "llm-config.ts")
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    match = re.search(r"export type PowerTier = ([^;]+);", path.read_text(encoding="utf-8"))
    assert match, "PowerTier is not declared as a union of string literals"
    assert set(re.findall(r"'([a-z]+)'", match.group(1))) == set(POWER_TIERS)

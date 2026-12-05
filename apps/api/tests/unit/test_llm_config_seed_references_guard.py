"""What a fresh install runs is the code defaults, and every model they name is catalogued.

Since 2026-12-05 the code defaults ARE production's configuration (``LLM_DEFAULTS``):
the configuration seed carries no slot row, so a fresh install has no override and
« Reset » restores exactly what it started from. A row in the seed would be a second
copy of the same configuration, and two copies drift.

The catalogue half stays: ``llm_config_seed.sql`` once pinned the ``image_generation``
slot to ``gpt-image-2`` while ``llm_pricing_seed.sql`` never created its ``llm_models``
row. A fresh install therefore booted with a slot naming a model the catalogue did not
carry: ``ModelCapabilitiesCache.get`` answered ``None`` and the runtime silently fell
back to ``CONSERVATIVE_DEFAULT``, whose ``is_reasoning_model=False`` makes the adapter
send sampling parameters to a reasoning model. Every code default must name a model
the catalogue seed carries (ADR-244, Lot 0a).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SEEDS = Path(__file__).resolve().parents[3].parent / "infrastructure" / "database" / "seeds"
_CONFIG_SEED = _SEEDS / "llm_config_seed.sql"
_CATALOGUE_SEED = _SEEDS / "llm_pricing_seed.sql"

#: ``    ('<provider>', '<model_name>', <int>, ...`` in the llm_models INSERT
_CATALOGUE_ROW = re.compile(r"^\s*\('([a-z]+)',\s*'([^']+)',\s*\d+,", re.MULTILINE)


def _catalogue_models() -> set[str]:
    text = _CATALOGUE_SEED.read_text(encoding="utf-8")
    return {model for _provider, model in _CATALOGUE_ROW.findall(text)}


def test_the_catalogue_parser_actually_finds_rows() -> None:
    """A regex that matches nothing would make this guard vacuously green."""
    catalogue = _catalogue_models()
    assert len(catalogue) >= 120, f"only {len(catalogue)} catalogue rows parsed"


def test_the_configuration_seed_carries_no_slot_row() -> None:
    """The code defaults are the configuration a fresh install runs: one copy, not two."""
    text = _CONFIG_SEED.read_text(encoding="utf-8")
    statements = [line for line in text.splitlines() if line.strip() and not line.startswith("--")]
    assert statements == [], f"llm_config_seed.sql writes rows again: {statements[:3]}"


def test_every_code_default_has_a_catalogue_row() -> None:
    """The code defaults must be reachable on a reference install too.

    ``FALLBACK_MODELS_DEFAULT`` was the live counter-example: it named
    ``claude-sonnet-4-5``, absent from the catalogue entirely, and
    ``deepseek-chat``, deactivated — so the failover chain had no reachable
    target and nothing said so. Both registries knew those names, which is why
    the deprecation guard could not catch it: the question is not "does the
    model exist in the world" but "does this deployment carry a row for it".
    """
    from src.core.constants import FALLBACK_MODELS_DEFAULT
    from src.domains.llm_config.constants import LLM_DEFAULTS

    catalogue = _catalogue_models()
    named = {config.model for config in LLM_DEFAULTS.values() if config.model}
    named.update(part.strip() for part in FALLBACK_MODELS_DEFAULT.split(",") if part.strip())

    missing = sorted(model for model in named if model not in catalogue)
    assert missing == [], (
        "these code defaults name a model with no llm_models row in "
        f"llm_pricing_seed.sql: {missing}"
    )


def test_no_catalogue_row_declares_a_level_outside_the_ladder() -> None:
    """``reasoning_enum_values`` is the ONE catalogue value the runtime reads.

    It narrows the family's ladder, so it must speak the ladder's vocabulary.
    Four rows declared ``off`` — the pre-ADR-245 sentinel — and the narrowing
    silently dropped it: ``("none","high","max") ∩ {"off","high","max"}`` is
    ``("high","max")``, a ladder with no off switch. Nothing broke only because
    ``can_disable`` governs the off switch and put it back; the row was still
    declaring a level that does not exist, and the admin catalogue displayed it.
    """
    from src.core.reasoning_intent import LEVELS

    text = _CATALOGUE_SEED.read_text(encoding="utf-8")
    declared = re.findall(r"'(\[[^\]]*\])'::jsonb", text)
    ladders = [json.loads(raw) for raw in declared if raw.startswith('["')]
    assert len(ladders) >= 15, f"only {len(ladders)} ladders parsed — the regex stopped matching"

    unknown = sorted({level for ladder in ladders for level in ladder if level not in LEVELS})
    assert unknown == [], f"llm_pricing_seed.sql declares levels off the ladder: {unknown}"

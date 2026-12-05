"""Compliance test: every LLM_DEFAULTS entry must be valid against the
reasoning ladder of its model.

This mirrors the boot-time check so CI fails before merge if a future
LLM_DEFAULTS edit drifts from what its model accepts.

The test embeds a static reference of the catalogue rows a fresh install
gets (``llm_pricing_seed.sql``): only the models the defaults reference need
to be present, each with the ``reasoning_enum_values`` its row declares. We do
this rather than loading the real ModelCapabilitiesCache to keep the test
purely unit-scope (no DB dependency). The validator derives the family from
the PROVIDER, so the provider is passed: without it nothing would be checked.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from src.domains.llm_config.constants import LLM_DEFAULTS, LLM_TYPES_REGISTRY
from src.domains.llm_config.reasoning_validation import validate_reasoning_effort

# Model name -> the ``reasoning_enum_values`` of its row in llm_pricing_seed.sql
# (None = the row narrows nothing). Only the models referenced by LLM_DEFAULTS.
_REFERENCE_MATRIX: dict[str, list[str] | None] = {
    "claude-haiku-5-5": ["none", "low", "medium", "high", "xhigh", "max"],
    "claude-sonnet-5-5": ["none", "low", "medium", "high", "xhigh", "max"],
    "deepseek-flash": ["none", "low", "high", "max"],
    "jev-1.14.0": None,
    "gpt-image-2.6-flare": None,
    "scribe_v2": None,
    "s2.1-pro-free": None,
}


def _build_caps(model: str) -> SimpleNamespace:
    """Build a SimpleNamespace fake of the model's capabilities from the reference."""
    if model not in _REFERENCE_MATRIX:
        pytest.fail(
            f"LLM_DEFAULTS references unknown model {model!r}. "
            f"Add it to _REFERENCE_MATRIX in this test file (and to "
            f"llm_pricing_seed.sql)."
        )
    return SimpleNamespace(model_id=model, reasoning_enum_values=_REFERENCE_MATRIX[model])


@pytest.mark.unit
@pytest.mark.parametrize("llm_type", sorted(LLM_DEFAULTS.keys()))
def test_llm_default_entry_is_matrix_compliant(llm_type: str) -> None:
    """Every LLM_DEFAULTS entry must validate against the ladder of its model.

    CI fails before merge if a future edit drifts.
    """
    cfg = LLM_DEFAULTS[llm_type]
    caps = _build_caps(cfg.model)
    # Raises a structured 422 if invalid - fails the test with a clear ctx
    # (model + provided + allowed/range).
    validate_reasoning_effort(caps, cfg.reasoning_effort, provider=cfg.provider)


@pytest.mark.unit
def test_llm_defaults_cardinality() -> None:
    """Sanity check: at least 30 LLM types must be defined.

    Guards against accidental deletions during refactors.
    """
    assert len(LLM_DEFAULTS) >= 30, f"LLM_DEFAULTS has only {len(LLM_DEFAULTS)} entries"


@pytest.mark.unit
def test_no_default_speech_slot_names_a_voice() -> None:
    """A voice belongs to the account that chose it, never to a fresh install.

    The defaults are production's configuration (2026-12-05), whose speech slots
    speak with voices its administrator picked; a fresh install starts on the
    voices the code ships for the slot's provider (``voice/factory.py``).
    """
    speech = [
        slot for slot, meta in LLM_TYPES_REGISTRY.items() if meta.required_kind.value == "tts"
    ]
    assert speech, "the registry declares speech slots"
    for slot in speech:
        config = json.loads(LLM_DEFAULTS[slot].provider_config or "{}")
        assert not {"voice_female", "voice_male"} & set(config), slot

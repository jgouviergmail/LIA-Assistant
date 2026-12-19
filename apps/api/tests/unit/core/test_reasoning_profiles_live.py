"""The extended-thinking live model offers low/medium/high and no off switch;
the plain live model offers nothing to set (ADR-299, spec A10)."""

from __future__ import annotations

import pytest

from src.core.reasoning_profiles import FAMILIES, resolve_reasoning_profile

pytestmark = pytest.mark.unit


def test_extended_thinking_ladder() -> None:
    profile = resolve_reasoning_profile("gemini_live", "gemini-3.8-live-extended-thinking")
    assert profile.family == "gemini_live_level"
    assert profile.levels == ("low", "medium", "high")
    assert profile.can_disable is False
    assert "gemini_live_level" in FAMILIES


def test_plain_live_model_offers_no_level() -> None:
    profile = resolve_reasoning_profile("gemini_live", "gemini-3.8-live")
    assert profile.levels == ()


def test_gemini_4_live_offers_no_level_either() -> None:
    """Its LOW..HIGH levels change its tool lifecycle: LIA keeps its fast default mode."""
    profile = resolve_reasoning_profile("gemini_live", "gemini-4-live")
    assert profile.levels == ()
    assert profile.source == "unknown"


def test_gemini_live_1_offers_no_level_either() -> None:
    """The same two lifecycles as Gemini 4 Live (read 2026-12-17): the fast mode alone."""
    profile = resolve_reasoning_profile("gemini_live", "gemini-live-1")
    assert profile.levels == ()
    assert profile.source == "unknown"

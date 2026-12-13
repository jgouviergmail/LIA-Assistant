"""How many tools the ReAct slot's model takes, read through one door (ADR-404).

Measured on 2026-12-07: several models refuse LIA's whole catalogue (an error, or an
EMPTY answer with no error at all) and take 128 tools; models whose vendor defers tool
loading take every tool without carrying them. Frequent exchanges are offered when the
ReAct model can be offered every tool: deferred, or within the eager ceiling a turn applies
(the operator's cap lowered to the model's) and its window.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

import src.core.tool_capacity as tool_capacity
from src.core.config import settings
from src.core.tool_capacity import (
    ToolCapacity,
    eager_tool_ceiling,
    frequent_exchanges_supported,
    publish_react_catalogue,
    published_react_catalogue,
    slot_tool_capacity,
)
from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache
from src.infrastructure.llm.model_profiles import ModelProfile

pytestmark = pytest.mark.unit

_CATALOGUE_TOOLS = 369


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    ModelCapabilitiesCache.reset()
    tool_capacity._published.clear()
    yield
    ModelCapabilitiesCache.reset()
    tool_capacity._published.clear()


def _slot(monkeypatch: pytest.MonkeyPatch, provider: str, model: str, **profile: Any) -> None:
    """Configure the ReAct slot on ``provider``/``model``, known to the catalogue as ``profile``."""
    import src.core.llm_config_helper as helper

    monkeypatch.setattr(
        helper,
        "get_llm_config_for_agent",
        lambda _settings, _slot: SimpleNamespace(provider=provider, model=model),
    )
    ModelCapabilitiesCache._cache = {model: ModelProfile(model_id=model, **profile)}
    ModelCapabilitiesCache._loaded = True


class TestTheSlotsCapacity:
    def test_a_model_the_catalogue_does_not_know_takes_what_every_model_took(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "openai", "known-elsewhere")
        ModelCapabilitiesCache._cache = {}

        assert slot_tool_capacity() == ToolCapacity(defers=False, max_tools=None)

    def test_a_deferring_model_of_a_provider_with_a_mechanism_defers(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "anthropic", "claude-x", supports_deferred_tools=True, max_tools=None)

        assert slot_tool_capacity() == ToolCapacity(defers=True, max_tools=None)

    def test_the_flag_is_inert_where_lia_has_no_mechanism(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "gemini", "gemini-x", supports_deferred_tools=True)

        assert slot_tool_capacity().defers is False

    def test_the_eager_ceiling_is_the_operators_cap_lowered_to_the_models(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "react_agent_max_tools", 300)
        _slot(monkeypatch, "openai", "gpt-x", max_tools=128)
        assert eager_tool_ceiling() == 128

        _slot(monkeypatch, "openai", "gpt-y", max_tools=None)
        assert eager_tool_ceiling() == 300

        _slot(monkeypatch, "openai", "gpt-z", max_tools=500)
        assert eager_tool_ceiling() == 300


class TestFrequentExchanges:
    @pytest.fixture(autouse=True)
    def _a_cap_that_holds_the_catalogue(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The operator's cap is not what these cases are about: it holds the catalogue."""
        monkeypatch.setattr(settings, "react_agent_max_tools", _CATALOGUE_TOOLS)

    def test_a_deferring_model_takes_every_tool_whatever_its_ceiling(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "openai", "gpt-x", supports_deferred_tools=True, max_tools=128)
        publish_react_catalogue(_CATALOGUE_TOOLS, 120_000)
        monkeypatch.setattr(tool_capacity, "every_tool_token_budget", lambda: 1)

        assert frequent_exchanges_supported() is True

    def test_a_deferring_model_takes_every_tool_whatever_the_operators_cap(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "anthropic", "claude-x", supports_deferred_tools=True)
        publish_react_catalogue(_CATALOGUE_TOOLS, 120_000)
        monkeypatch.setattr(settings, "react_agent_max_tools", _CATALOGUE_TOOLS // 4)

        assert frequent_exchanges_supported() is True

    def test_an_operators_cap_below_the_catalogue_withdraws_them_from_an_eager_model(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Every frequent turn would keep the relevance selection (fallback `cap`):
        # offering the rhythm would be a promise no turn keeps.
        _slot(monkeypatch, "deepseek", "ds-x")
        publish_react_catalogue(_CATALOGUE_TOOLS, 80_000)
        monkeypatch.setattr(tool_capacity, "every_tool_token_budget", lambda: 500_000)
        monkeypatch.setattr(settings, "react_agent_max_tools", _CATALOGUE_TOOLS - 1)

        assert frequent_exchanges_supported() is False

    def test_a_ceiling_below_the_catalogue_withdraws_them(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "openai", "gpt-x", max_tools=128)
        publish_react_catalogue(_CATALOGUE_TOOLS, 80_000)

        assert frequent_exchanges_supported() is False

    def test_a_ceiling_that_holds_the_catalogue_keeps_them(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "deepseek", "ds-x", max_tools=_CATALOGUE_TOOLS)
        publish_react_catalogue(_CATALOGUE_TOOLS, 80_000)
        monkeypatch.setattr(tool_capacity, "every_tool_token_budget", lambda: 500_000)

        assert frequent_exchanges_supported() is True

    def test_before_the_boot_measured_the_catalogue_a_ceiling_reads_as_refusing_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "openai", "gpt-x", max_tools=128)

        assert published_react_catalogue() is None
        assert frequent_exchanges_supported() is False

    def test_a_model_with_no_ceiling_and_no_measured_catalogue_keeps_them(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _slot(monkeypatch, "qwen", "qwen-x")

        assert frequent_exchanges_supported() is True

    @pytest.mark.parametrize(
        ("budget", "expected"), [(64_000, False), (125_000, True), (None, True)]
    )
    def test_the_catalogue_must_fit_the_share_of_the_window_it_may_take(
        self, monkeypatch: pytest.MonkeyPatch, budget: int | None, expected: bool
    ) -> None:
        _slot(monkeypatch, "ollama", "local-x")
        publish_react_catalogue(_CATALOGUE_TOOLS, 125_000)
        monkeypatch.setattr(tool_capacity, "every_tool_token_budget", lambda: budget)

        assert frequent_exchanges_supported() is expected

    def test_a_new_publication_replaces_the_previous_one(self) -> None:
        publish_react_catalogue(10, 1_000)
        publish_react_catalogue(_CATALOGUE_TOOLS, 80_000)

        catalogue = published_react_catalogue()
        assert catalogue is not None
        assert (catalogue.tools, catalogue.schema_tokens) == (_CATALOGUE_TOOLS, 80_000)


class TestTokenBudget:
    @pytest.fixture(autouse=True)
    def _fraction(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
        monkeypatch.setattr(settings, "react_cross_turn_cache_max_window_fraction", 0.5)
        yield

    def test_the_budget_is_the_slot_window_times_the_fraction(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "src.core.llm_config_helper.get_effective_context_window_for_slot",
            lambda slot: 128_000 if slot == "react_agent" else 0,
        )
        assert tool_capacity.every_tool_token_budget() == 64_000

    def test_an_unknown_window_sets_no_budget(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "src.core.llm_config_helper.get_effective_context_window_for_slot", lambda _slot: 0
        )
        assert tool_capacity.every_tool_token_budget() is None

    def test_an_unreadable_window_sets_no_budget(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def boom(_slot: str) -> int:
            raise RuntimeError("catalogue unavailable")

        monkeypatch.setattr(
            "src.core.llm_config_helper.get_effective_context_window_for_slot", boom
        )
        assert tool_capacity.every_tool_token_budget() is None

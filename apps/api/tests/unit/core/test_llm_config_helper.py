"""Unit tests for LLM Config Helper.

Tests the resolution flow: LLM_DEFAULTS (code) → DB override cache → Effective config.
The `settings` parameter is kept for backward compatibility but ignored.
"""

from unittest.mock import patch

import pytest

from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import (
    get_all_llm_configs,
    get_llm_config_for_agent,
    may_write_its_reasoning,
    short_answer_config,
)
from src.core.reasoning_intent import ReasoningIntent
from src.core.reasoning_profiles import ReasoningProfile
from src.domains.llm_config.constants import LLM_DEFAULTS


@pytest.fixture(autouse=True)
def _no_cache_overrides():
    """Ensure no cache overrides interfere with tests."""
    with patch(
        "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
        return_value=None,
    ):
        yield


class TestGetLLMConfigForAgent:
    """Tests for get_llm_config_for_agent function (reads from LLM_DEFAULTS).

    Assertions are relative to LLM_DEFAULTS (the single source of truth): the
    tests verify the resolution mechanism, not frozen business values —
    hardcoded models/temperatures silently drift when defaults evolve.
    """

    @pytest.mark.parametrize(
        "agent_type",
        [
            "hitl_classifier",
            "response",
            "planner",
            "emails_agent",
            "hitl_classifier",
            "hitl_question_generator",
        ],
    )
    def test_returns_defaults(self, agent_type):
        """Test config without override is exactly the LLM_DEFAULTS entry."""
        config = get_llm_config_for_agent(None, agent_type)

        assert isinstance(config, LLMAgentConfig)
        assert config == LLM_DEFAULTS[agent_type]

    def test_all_registered_types_supported(self):
        """Test all LLM_DEFAULTS types return valid configs."""
        for agent_type in LLM_DEFAULTS:
            config = get_llm_config_for_agent(None, agent_type)
            assert isinstance(config, LLMAgentConfig), f"{agent_type} failed"

    def test_invalid_agent_type_raises_error(self):
        """Test invalid agent type raises ValueError."""
        with pytest.raises(ValueError, match="Unknown agent_type 'invalid'"):
            get_llm_config_for_agent(None, "invalid")

    @pytest.mark.parametrize("agent_type", ["contact_agent", "contacts_agent", "sms_agent"])
    def test_a_retired_domain_slot_is_refused(self, agent_type):
        """Test a caller of a slot ADR-371 retired fails aloud, never on a neighbour's model."""
        with pytest.raises(ValueError, match="Unknown agent_type"):
            get_llm_config_for_agent(None, agent_type)

    def test_alias_email_agent(self):
        """Test alias 'email_agent' → 'emails_agent'."""
        config = get_llm_config_for_agent(None, "email_agent")
        expected = get_llm_config_for_agent(None, "emails_agent")
        assert config == expected

    def test_settings_parameter_is_ignored(self):
        """Test settings parameter is accepted but ignored."""
        config_none = get_llm_config_for_agent(None, "hitl_classifier")
        config_obj = get_llm_config_for_agent(object(), "hitl_classifier")
        assert config_none == config_obj


class TestCacheOverrideMerge:
    """Tests for DB override merging via LLMConfigOverrideCache."""

    def test_override_model_only(self):
        """Test partial override (only model) merges with defaults."""
        with patch(
            "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
            return_value={"model": "gpt-4.1-mini"},
        ):
            config = get_llm_config_for_agent(None, "hitl_classifier")

        assert config.model == "gpt-4.1-mini"  # Overridden
        assert config.provider == LLM_DEFAULTS["hitl_classifier"].provider  # From defaults
        assert config.temperature == LLM_DEFAULTS["hitl_classifier"].temperature  # From defaults

    def test_override_multiple_fields(self):
        """Test multiple field overrides merge correctly."""
        with patch(
            "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
            return_value={
                "model": "claude-sonnet-4-5",
                "provider": "anthropic",
                "temperature": 0.7,
            },
        ):
            config = get_llm_config_for_agent(None, "hitl_classifier")

        assert config.model == "claude-sonnet-4-5"
        assert config.provider == "anthropic"
        assert config.temperature == 0.7
        assert config.top_p == 1.0  # From defaults

    def test_no_override_returns_defaults(self):
        """Test None override returns pure defaults."""
        with patch(
            "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
            return_value=None,
        ):
            config = get_llm_config_for_agent(None, "hitl_classifier")

        assert config == LLM_DEFAULTS["hitl_classifier"]

    def test_empty_string_overrides_are_treated_as_unset(self):
        """An empty string is never a valid provider/model — it is legacy row
        poisoning, not a choice. Prod carried 24 override rows with
        provider='' (some since 2026-04): the admin dialog copied the empty
        effective provider back on every save (self-perpetuating), got an
        empty model catalogue, and routed the admin into the uncoerced
        free-text path that produced the qwen3.8-max 422s (2026-08-14).
        Merge must fall back to the default, exactly like None."""
        with patch(
            "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
            return_value={"provider": "", "model": "gpt-4.1-mini"},
        ):
            config = get_llm_config_for_agent(None, "hitl_classifier")

        assert config.provider == LLM_DEFAULTS["hitl_classifier"].provider
        assert config.model == "gpt-4.1-mini"


class TestGetAllLLMConfigs:
    """Tests for get_all_llm_configs function."""

    def test_returns_all_registered_types(self):
        """Test returns dict with all LLM_DEFAULTS types."""
        configs = get_all_llm_configs(None)

        assert len(configs) == len(LLM_DEFAULTS)
        for agent_type in LLM_DEFAULTS:
            assert agent_type in configs

    def test_all_configs_are_llm_agent_config_instances(self):
        """Test all values are LLMAgentConfig instances."""
        configs = get_all_llm_configs(None)

        for agent, config in configs.items():
            assert isinstance(config, LLMAgentConfig), f"{agent} not LLMAgentConfig"

    def test_configs_serialize_to_dict(self):
        """Test configs can be serialized to dict."""
        configs = get_all_llm_configs(None)

        for _agent, config in configs.items():
            config_dict = config.model_dump()
            assert isinstance(config_dict, dict)
            assert "provider" in config_dict
            assert "model" in config_dict
            assert "temperature" in config_dict


class TestReasoningEffortSupport:
    """Tests for reasoning_effort parameter support in LLMAgentConfig.

    reasoning_effort is a discriminated union of pydantic models (enum /
    budget / toggle_budget shapes) stored as JSONB dicts in overrides —
    never a bare string.
    """

    def test_reasoning_effort_has_production_value(self):
        """Test reasoning_effort is set in LLM_DEFAULTS for reasoning-capable types.

        The slot is chosen from the registry rather than named: which slots use
        a reasoning model is a configuration decision, and pinning one here made
        the test fail when ADR-244 removed the ``router`` slot it happened to
        name.
        """
        reasoning_types = [k for k, v in LLM_DEFAULTS.items() if v.reasoning_effort is not None]
        assert reasoning_types, "expected at least one agent type with a reasoning default"
        slot = reasoning_types[0]
        config = get_llm_config_for_agent(None, slot)
        assert config.reasoning_effort is not None
        assert config.reasoning_effort == LLM_DEFAULTS[slot].reasoning_effort

    def test_reasoning_effort_none_for_non_reasoning_types(self):
        """Test reasoning_effort resolves to None for types without a reasoning default."""
        none_types = [k for k, v in LLM_DEFAULTS.items() if v.reasoning_effort is None]
        assert none_types, "expected at least one agent type without reasoning default"
        config = get_llm_config_for_agent(None, none_types[0])
        assert config.reasoning_effort is None

    def test_reasoning_effort_via_override(self):
        """Test reasoning_effort can be set via DB override (JSONB dict shape)."""
        with patch(
            "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
            return_value={"reasoning_effort": {"effort": "medium"}, "model": "o3-mini"},
        ):
            config = get_llm_config_for_agent(None, "planner")

        assert config.reasoning_effort == ReasoningIntent(level="medium")
        assert config.model == "o3-mini"


class TestGetEffectiveContextWindow:
    """Context-window resolution: DB-backed catalogue first, table as safety net.

    Summarization triggers and compaction sizing previously read only the
    hand-maintained ``MODEL_CONTEXT_WINDOWS`` table, which drifts from what the
    admin LLM catalogue (``llm_models`` → ``ModelCapabilitiesCache``) declares.
    All tests are hermetic: the cache is patched, never loaded from a DB.
    """

    _CACHE = "src.infrastructure.llm.model_capabilities_cache.ModelCapabilitiesCache"

    @staticmethod
    def _profile(max_input_tokens: int, provenance: str = "imported"):
        """A catalogue profile, curated by default.

        Since ADR-244 the provenance arbitrates: a ``declared`` row carries the
        column defaults nobody curated (89 of 114 rows were in that state, with
        ``gpt-5.2`` at 8 192 against a real 272 000) and must not beat the
        hand-maintained table. These tests describe the curated case, so they
        pass ``imported`` explicitly; ``test_declared_cache_value_defers`` below
        covers the other branch.
        """
        from src.infrastructure.llm.model_profiles import ModelProfile

        return ModelProfile(
            max_input_tokens=max_input_tokens,
            model_id="test-model",
            capability_provenance=provenance,
        )

    def test_declared_cache_value_defers_to_the_table(self):
        """An uncurated row loses: it carries the 8192 column default."""
        from src.core.llm_config_helper import get_effective_context_window

        with patch(f"{self._CACHE}.get", return_value=self._profile(8_192, "declared")):
            assert get_effective_context_window("deepseek-chat") == 128_000

    def test_cache_value_wins_over_table(self):
        """The DB-backed cache is the source of truth when the row is curated."""
        from src.core.config.llm import get_model_context_window
        from src.core.llm_config_helper import get_effective_context_window

        with patch(f"{self._CACHE}.get", return_value=self._profile(1_000_000)):
            assert get_effective_context_window("deepseek-chat") == 1_000_000
        # The table would have said something else entirely.
        assert get_model_context_window("deepseek-chat") == 128_000

    def test_the_table_knows_the_current_deepseek_name(self):
        """The safety net must not answer the default for a 1M-window model.

        ``deepseek-flash`` (DeepSeek-V4.1-Flash) matches no ``deepseek-v4``
        prefix, so without its own entry a fresh install -- whose seeded row is
        ``declared`` and therefore distrusted -- would compact at 128 000.
        """
        from src.core.config.llm import get_model_context_window

        assert get_model_context_window("deepseek-flash") == 1_000_000

    def test_normalized_name_retries_the_cache(self):
        """Date-suffixed model ids hit the cache after normalization."""
        from src.core.llm_config_helper import get_effective_context_window

        def cache_get(model):
            return self._profile(272_000) if model == "gpt-5-mini" else None

        with patch(f"{self._CACHE}.get", side_effect=cache_get):
            assert get_effective_context_window("gpt-5-mini-2026-01-01") == 272_000

    def test_non_positive_cache_value_falls_back_to_table(self):
        """A zero/absent DB value must never produce a 0-token window."""
        from src.core.config.llm import get_model_context_window
        from src.core.llm_config_helper import get_effective_context_window

        with patch(f"{self._CACHE}.get", return_value=self._profile(0)):
            assert get_effective_context_window("gpt-4.1-mini") == get_model_context_window(
                "gpt-4.1-mini"
            )

    def test_unknown_model_falls_back_to_table_prefix_match(self):
        from src.core.config.llm import get_model_context_window
        from src.core.llm_config_helper import get_effective_context_window

        with patch(f"{self._CACHE}.get", return_value=None):
            assert get_effective_context_window("gpt-4.1-mini-2099-12") == get_model_context_window(
                "gpt-4.1-mini-2099-12"
            )

    def test_fully_unknown_model_returns_default(self):
        from src.core.config.llm import DEFAULT_CONTEXT_WINDOW
        from src.core.llm_config_helper import get_effective_context_window

        with patch(f"{self._CACHE}.get", return_value=None):
            assert get_effective_context_window("totally-unknown-model") == DEFAULT_CONTEXT_WINDOW


class TestShortAnswerConfig:
    """A caller with a slot of its OWN keeps the slot's budget (ADR-244: the
    configuration lives in ``llm_config_overrides``, edited by the admin); only
    a caller borrowing a shared slot sizes its own cap. The digest used to pass
    a constant that silently overrode what an administrator typed."""

    @staticmethod
    def _slot(max_tokens: int = 1_000) -> LLMAgentConfig:
        return LLMAgentConfig(
            provider="deepseek",
            model="deepseek-flash",
            temperature=0.2,
            max_tokens=max_tokens,
            top_p=1.0,
            frequency_penalty=0.0,
            presence_penalty=0.0,
        )

    @staticmethod
    def _profile(can_disable: bool) -> ReasoningProfile:
        return ReasoningProfile(
            "deepseek_toggle", ("none", "low", "high", "max"), False, None, can_disable, True
        )

    def test_without_a_cap_the_slots_budget_stays_and_reasoning_is_off(self) -> None:
        with (
            patch("src.core.llm_config_helper.get_llm_config_for_agent", return_value=self._slot()),
            patch(
                "src.core.llm_config_helper.resolve_reasoning_profile",
                return_value=self._profile(can_disable=True),
            ),
        ):
            config = short_answer_config("email_digest")
        assert config.max_tokens == 1_000
        assert config.reasoning_effort == ReasoningIntent(level="none")

    def test_a_caller_borrowing_a_shared_slot_still_sizes_its_own_cap(self) -> None:
        with (
            patch("src.core.llm_config_helper.get_llm_config_for_agent", return_value=self._slot()),
            patch(
                "src.core.llm_config_helper.resolve_reasoning_profile",
                return_value=self._profile(can_disable=True),
            ),
        ):
            config = short_answer_config("response", max_tokens=150)
        assert config.max_tokens == 150

    def test_where_reasoning_cannot_stop_nothing_is_touched(self) -> None:
        with (
            patch("src.core.llm_config_helper.get_llm_config_for_agent", return_value=self._slot()),
            patch(
                "src.core.llm_config_helper.resolve_reasoning_profile",
                return_value=self._profile(can_disable=False),
            ),
        ):
            config = short_answer_config("email_digest", max_tokens=150)
        assert config.max_tokens == 1_000
        assert config.reasoning_effort is None


class TestMayWriteItsReasoning:
    """Whether a prompt may ask the slot's model to write its reasoning in its answer.

    Two facts decide: what the generation declines (``ClaudeSurface.refuses_written_reasoning``)
    and whether the slot already thinks on its own, where the instruction asks twice."""

    @staticmethod
    def _slot(provider: str, model: str, level: str | None) -> LLMAgentConfig:
        return LLMAgentConfig.model_validate(
            {
                "provider": provider,
                "model": model,
                "temperature": 0.2,
                "max_tokens": 1_000,
                "top_p": 1.0,
                "frequency_penalty": 0.0,
                "presence_penalty": 0.0,
                "reasoning_effort": None if level is None else {"level": level},
            }
        )

    @pytest.mark.parametrize("level", [None, "none", "low", "high"])
    @pytest.mark.parametrize(
        ("provider", "model"),
        [
            ("openai", "gpt-5.6"),
            ("gemini", "gemini-3-flash"),
            ("deepseek", "deepseek-flash"),
            ("qwen", "qwen3.8-max"),
            ("ollama", "a-tag-nobody-described"),
            ("anthropic", "claude-sonnet-4-6"),
            ("anthropic", "claude-sonnet-5"),
        ],
    )
    def test_a_model_that_declines_nothing_may_whatever_its_depth(
        self, provider: str, model: str, level: str | None
    ) -> None:
        assert may_write_its_reasoning(self._slot(provider, model, level)) is True

    @pytest.mark.parametrize("level", [None, "provider_default", "low", "medium", "max"])
    @pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5"])
    def test_a_model_that_may_decline_is_not_asked_while_it_thinks(
        self, model: str, level: str | None
    ) -> None:
        """Nothing asked is thinking too: these generations think unless told otherwise."""
        assert may_write_its_reasoning(self._slot("anthropic", model, level)) is False

    @pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5"])
    def test_with_its_thinking_off_the_written_block_is_its_only_deliberation(
        self, model: str
    ) -> None:
        assert may_write_its_reasoning(self._slot("anthropic", model, "none")) is True

    @pytest.mark.parametrize("model", ["claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2"])
    def test_an_off_switch_the_model_does_not_have_changes_nothing(self, model: str) -> None:
        """``none`` is coerced to its lowest depth: it thinks all the same."""
        assert may_write_its_reasoning(self._slot("anthropic", model, "none")) is False

    @pytest.mark.parametrize("level", [None, "none", "low"])
    def test_a_claude_model_nobody_declared_is_not_asked(self, level: str | None) -> None:
        """Its off switch translates to no kwarg, so it may think — and it may decline."""
        assert may_write_its_reasoning(self._slot("anthropic", "claude-opus-6", level)) is False

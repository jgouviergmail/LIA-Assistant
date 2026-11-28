"""Tests for LLM config constants (LLM_TYPES_REGISTRY + LLM_DEFAULTS)."""

import pytest

from src.core.llm_agent_config import LLMAgentConfig
from src.domains.llm_config.constants import (
    LLM_CATEGORIES_ORDER,
    LLM_DEFAULTS,
    LLM_PROVIDERS,
    LLM_TYPES_REGISTRY,
    LLMTypeMetadata,
)


class TestLLMDefaults:
    """Tests for LLM_DEFAULTS dictionary."""

    def test_all_registry_types_have_defaults(self) -> None:
        """Every type in the registry must have a corresponding default config."""
        for llm_type in LLM_TYPES_REGISTRY:
            assert (
                llm_type in LLM_DEFAULTS
            ), f"LLM_TYPES_REGISTRY has '{llm_type}' but LLM_DEFAULTS does not"

    def test_all_defaults_have_registry_entry(self) -> None:
        """Every default config must have a corresponding registry entry."""
        for llm_type in LLM_DEFAULTS:
            assert (
                llm_type in LLM_TYPES_REGISTRY
            ), f"LLM_DEFAULTS has '{llm_type}' but LLM_TYPES_REGISTRY does not"

    def test_defaults_are_llm_agent_config(self) -> None:
        """All defaults must be LLMAgentConfig instances."""
        for llm_type, config in LLM_DEFAULTS.items():
            assert isinstance(
                config, LLMAgentConfig
            ), f"LLM_DEFAULTS['{llm_type}'] is {type(config)}, expected LLMAgentConfig"

    def test_default_count(self) -> None:
        """A newly exposed configuration slot must be an intentional addition."""
        assert (
            len(LLM_DEFAULTS) == 86
        )  # Includes discussion stages and the private World translator; ADR-374 retired 9;
        # ADR-390 added the automatic execution engine's decision slot. Since then: the
        # focus coach, the Theatre's research, actor and feedback slots, and the World
        # companion's remarks and the Language Quarter's partner and coach, the inbox
        # analysis' sort and brief (2026-11-24), a ticket's contract check (lot 29b), the
        # transcription of a document's pictures, one page per call (ADR-400), and the Media
        # section's curator and translation (2026-11-27).

    @pytest.mark.parametrize(
        "llm_type,expected_provider,expected_model",
        [
            ("hitl_classifier", "openai", "gpt-4.1-mini"),
            ("response", "qwen", "qwen3.5-plus"),
            ("planner", "qwen", "qwen3.5-plus"),
            ("mcp_app_react_agent", "anthropic", "claude-opus-4-6"),
            ("subagent", "qwen", "qwen3.5-plus"),
        ],
    )
    def test_key_defaults(self, llm_type: str, expected_provider: str, expected_model: str) -> None:
        """Verify key default values."""
        config = LLM_DEFAULTS[llm_type]
        assert config.provider == expected_provider
        assert config.model == expected_model

    def test_the_radio_verifier_has_the_writers_room(self) -> None:
        """A verdict over a whole analysis, its reasoning included, fits in the cap
        (measured 2026-09-26: three refusals at exactly the former 4 000 tokens)."""
        verifier = LLM_DEFAULTS["radio_verifier"].max_tokens
        writer = LLM_DEFAULTS["radio_writer"].max_tokens
        assert verifier is not None and writer is not None
        assert verifier >= writer

    def test_planner_has_timeout(self) -> None:
        """Planner timeout raised to 90s (ADR-221: prod p99 44.7s over 30d)."""
        assert LLM_DEFAULTS["planner"].timeout_seconds == 90

    def test_mcp_app_react_agent_has_timeout(self) -> None:
        """MCP App ReAct agent should have a 120s timeout."""
        assert LLM_DEFAULTS["mcp_app_react_agent"].timeout_seconds == 120

    def test_all_entries_have_timeout(self) -> None:
        """All LLM defaults should have an explicit timeout_seconds."""
        for llm_type, config in LLM_DEFAULTS.items():
            assert config.timeout_seconds is not None, f"{llm_type} missing timeout_seconds"


class TestLLMTypesRegistry:
    """Tests for LLM_TYPES_REGISTRY."""

    def test_registry_entries_are_metadata(self) -> None:
        """All entries should be LLMTypeMetadata instances."""
        for llm_type, meta in LLM_TYPES_REGISTRY.items():
            assert isinstance(meta, LLMTypeMetadata)
            assert meta.llm_type == llm_type

    def test_all_categories_in_order(self) -> None:
        """All categories used in registry should be in LLM_CATEGORIES_ORDER."""
        used_categories = {m.category for m in LLM_TYPES_REGISTRY.values()}
        for cat in used_categories:
            assert (
                cat in LLM_CATEGORIES_ORDER
            ), f"Category '{cat}' used in registry but not in LLM_CATEGORIES_ORDER"


class TestLLMProviders:
    """Tests for LLM_PROVIDERS."""

    def test_known_providers(self) -> None:
        """Should have all 9 known providers (chat + voice catalogue)."""
        expected = {
            "openai",
            "anthropic",
            "deepseek",
            "perplexity",
            "ollama",
            "gemini",
            "qwen",
            "elevenlabs",  # ADR-080 (STT) + ADR-081 (TTS)
            "edge",  # ADR-081 (free TTS provider, default)
            "typesafe",  # Native decision API, separate from chat adapters.
            "fishaudio",  # ADR-345 (speech synthesis, transcription, voice library)
        }
        assert set(LLM_PROVIDERS.keys()) == expected

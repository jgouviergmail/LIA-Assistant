"""Tests for LLM config constants (LLM_TYPES_REGISTRY + LLM_DEFAULTS)."""

import pytest

from src.core.llm_agent_config import LLMAgentConfig
from src.domains.llm.models import LLMModelKindEnum
from src.domains.llm_config.constants import (
    CATEGORY_JEV,
    LLM_CATEGORIES_ORDER,
    LLM_CATEGORY_LAYOUT,
    LLM_DEFAULTS,
    LLM_DISPLAY_ORDER,
    LLM_PROVIDERS,
    LLM_TYPES_REGISTRY,
    LLMTypeMetadata,
    llm_category_of,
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
            len(LLM_DEFAULTS) == 91
        )  # Includes discussion stages and the private World translator; ADR-374 retired 9;
        # ADR-390 added the automatic execution engine's decision slot. Since then: the
        # focus coach, the Theatre's research, actor and feedback slots, and the World
        # companion's remarks and the Language Quarter's partner and coach, the inbox
        # analysis' sort and brief (2026-11-24), a ticket's contract check (lot 29b), the
        # transcription of a document's pictures, one page per call (ADR-400), and the Media
        # section's curator and translation (2026-11-27).
        # News adds translation, manual article assistance and opt-in feed curation, then
        # the decision slot that files articles under categories (2026-12-02). The
        # LLM-as-judge ``evaluator`` left with its pipeline, which nothing called
        # (2026-12-04, ADR-107 amendment b). ADR-415 adds the decision slot that judges
        # whether a new memory is lasting or passing (2026-12-10). ADR-325 adds the one
        # that observes whether a story was already told, and the one that holds the
        # psyche self-report against an independent reading (2026-12-15). The passage
        # reranking of the knowledge spaces adds one slot its two usages share (2026-12-21).
        # ``query_agent`` left with the compiled agent that alone asked for it and that
        # nothing ever ran (2026-12-22, ADR-107 amendment b). The selection of the
        # memories a turn should have in mind adds one slot (2026-12-22). The four
        # extraction observers left with their slots (2026-12-23, ADR-325 amendment (b)).
        # The transcription of a set of documents into a checked dataset adds one slot
        # (2026-12-24). The model that lives in an autonomous account adds one, mirrored
        # from the loop's (2026-12-24).

    def test_the_radio_verifier_has_the_writers_room(self) -> None:
        """A verdict over a whole analysis, its reasoning included, fits in the cap
        (measured 2026-09-26: three refusals at exactly the former 4 000 tokens)."""
        verifier = LLM_DEFAULTS["radio_verifier"].max_tokens
        writer = LLM_DEFAULTS["radio_writer"].max_tokens
        assert verifier is not None and writer is not None
        assert verifier >= writer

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


class TestLLMCategoryLayout:
    """The admin screen's rubrics: one declaration of where a slot stands (owner, 2026-12-01)."""

    def test_every_slot_is_filed_once_in_display_order(self) -> None:
        assert sorted(LLM_DISPLAY_ORDER) == sorted(LLM_TYPES_REGISTRY)
        assert len(set(LLM_DISPLAY_ORDER)) == len(LLM_DISPLAY_ORDER)
        assert [slot for slots in LLM_CATEGORY_LAYOUT.values() for slot in slots] == list(
            LLM_DISPLAY_ORDER
        )

    def test_no_rubric_is_a_catch_all(self) -> None:
        # « Background tasks » and « Specialized » said nothing of what a slot serves.
        assert "background" not in LLM_CATEGORIES_ORDER
        assert "specialized" not in LLM_CATEGORIES_ORDER
        assert all(LLM_CATEGORY_LAYOUT[category] for category in LLM_CATEGORIES_ORDER)

    def test_every_native_decision_stands_under_jev_and_nothing_else_does(self) -> None:
        decisions = {
            slot
            for slot, meta in LLM_TYPES_REGISTRY.items()
            if meta.required_kind == LLMModelKindEnum.decision
        }
        assert decisions
        assert set(LLM_CATEGORY_LAYOUT[CATEGORY_JEV]) == decisions
        assert {LLM_TYPES_REGISTRY[slot].category for slot in decisions} == {CATEGORY_JEV}

    @pytest.mark.parametrize(
        "feature",
        [
            ("news_translation", "news_article", "news_curator"),
            ("theatre_research", "theatre_actor", "theatre_feedback"),
            ("language_partner", "language_coach"),
            ("heartbeat_decision", "heartbeat_message"),
            ("discussion_context", "discussion_decision", "discussion_message"),
            ("journal_extraction", "journal_consolidation"),
            ("image_generation", "image_prompt_enhancement"),
            ("mail_analysis_sort", "mail_analysis_brief"),
            ("voice_transcription", "voice_tts"),
        ],
    )
    def test_the_slots_of_one_feature_follow_each_other(self, feature: tuple[str, ...]) -> None:
        places = [LLM_DISPLAY_ORDER.index(slot) for slot in feature]
        assert places == list(range(places[0], places[0] + len(feature)))
        assert len({llm_category_of(slot) for slot in feature}) == 1

    def test_a_slot_s_rubric_is_the_layout_s(self) -> None:
        for category, slots in LLM_CATEGORY_LAYOUT.items():
            for slot in slots:
                assert LLM_TYPES_REGISTRY[slot].category == category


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

"""
Tests for ForEachConfirmationInteraction.

Tests the HITL interaction for FOR_EACH bulk operations.
"""

import pytest

from src.core.config import settings
from src.core.i18n_hitl import HitlMessages, HitlMessageType


class TestForEachConfirmationTranslations:
    """Tests for FOR_EACH confirmation translations."""

    def test_get_translations_french(self) -> None:
        """Test French translations are complete."""
        translations = HitlMessages.get_for_each_confirm_translations("fr")

        assert "title" in translations
        assert "items_suffix" in translations
        assert "confirm_question" in translations

        # Verify French content
        assert translations["title"] == "Confirmation d'opération en masse"
        assert translations["act_send"] == "Cette action va envoyer {items}."

    def test_get_translations_english(self) -> None:
        """Test English translations are complete."""
        translations = HitlMessages.get_for_each_confirm_translations("en")

        assert translations["title"] == "Bulk Operation Confirmation"
        assert translations["act_send"] == "This action will send {items}."
        assert translations["confirm_question"] == "Do you want to continue?"

    def test_get_translations_fallback_to_default(self) -> None:
        """An unknown language reads the instance's configured default."""
        translations = HitlMessages.get_for_each_confirm_translations("xx-unknown")

        assert translations == HitlMessages.get_for_each_confirm_translations(
            settings.default_language
        )

    def test_all_supported_languages(self) -> None:
        """Test all supported languages have translations."""
        languages = ["fr", "en", "es", "de", "it", "zh-CN"]

        for lang in languages:
            translations = HitlMessages.get_for_each_confirm_translations(lang)
            assert "title" in translations, f"Missing title for {lang}"
            # Every act a loop can state is a whole sentence of the language.
            acts = {key: said for key, said in translations.items() if key.startswith("act_")}
            assert set(acts) == {
                "act_send",
                "act_create",
                "act_update",
                "act_delete",
                "act_read",
                "act_other",
            }, lang
            assert all(said.count("{items}") == 1 for said in acts.values()), lang
            assert len(set(acts.values())) == len(acts), lang

    def test_all_supported_languages_have_the_singular_suffix(self) -> None:
        """A count of one item must not read as a plural ("1 éléments").

        zh-CN has no plural per CLDR — the value is duplicated anyway so the
        parity stays mechanical (same convention as the frontend `_one` keys).
        """
        languages = ["fr", "en", "es", "de", "it", "zh-CN"]

        for lang in languages:
            translations = HitlMessages.get_for_each_confirm_translations(lang)
            assert "items_suffix_one" in translations, f"Missing items_suffix_one for {lang}"


class TestForEachConfirmationFallback:
    """Tests for FOR_EACH confirmation fallback messages."""

    def test_fallback_message_french(self) -> None:
        """Test fallback message in French."""
        fallback = HitlMessages.get_fallback(HitlMessageType.FOR_EACH_CONFIRMATION, "fr")
        assert "éléments" in fallback.lower() or "action" in fallback.lower()

    def test_fallback_message_english(self) -> None:
        """Test fallback message in English."""
        fallback = HitlMessages.get_fallback(HitlMessageType.FOR_EACH_CONFIRMATION, "en")
        assert "items" in fallback.lower() or "action" in fallback.lower()


class TestForEachConfirmationInteractionBuildMessage:
    """Tests for ForEachConfirmationInteraction message building."""

    @pytest.fixture
    def interaction(self):
        """Create a ForEachConfirmationInteraction instance."""
        # We need to create a mock question generator
        from unittest.mock import Mock

        from src.domains.agents.services.hitl.interactions.for_each_confirmation import (
            ForEachConfirmationInteraction,
        )

        mock_generator = Mock()
        return ForEachConfirmationInteraction(question_generator=mock_generator)

    def test_build_confirmation_message_single_step(self, interaction) -> None:
        """Test building confirmation message with single step."""
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "send_email_tool", "for_each_max": 5}],
            total_affected=5,
            user_language="en",
        )

        assert "Bulk Operation Confirmation" in message
        assert "5" in message
        assert "send" in message.lower()

    def test_build_confirmation_message_multiple_steps(self, interaction) -> None:
        """Test building confirmation message with multiple steps."""
        message = interaction._build_confirmation_message(
            steps=[
                {"tool_name": "send_email_tool", "for_each_max": 5},
                {"tool_name": "create_event_tool", "for_each_max": 3},
            ],
            total_affected=8,
            user_language="fr",
        )

        assert "Confirmation" in message
        assert "8" in message
        assert "Operations" in message or "Opérations" in message

    def test_one_item_reads_in_the_singular_fr(self, interaction) -> None:
        """Prod 2026-08-17: the card read "Cette action va envoyer **1** éléments"."""
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "send_peer_message_tool", "for_each_max": 10}],
            total_affected=1,
            user_language="fr",
        )

        assert "**1** élément." in message
        assert "**1** éléments" not in message

    def test_one_item_reads_in_the_singular_en(self, interaction) -> None:
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "send_peer_message_tool", "for_each_max": 10}],
            total_affected=1,
            user_language="en",
        )

        assert "**1** item." in message
        assert "**1** items" not in message

    def test_two_items_keep_the_plural(self, interaction) -> None:
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "send_email_tool", "for_each_max": 5}],
            total_affected=2,
            user_language="fr",
        )

        assert "**2** éléments." in message

    def test_per_step_lines_prefer_the_real_count(self, interaction) -> None:
        """The operations list must state the measured count, not for_each_max.

        ``item_count`` is stamped on each step by the orchestrator once the
        providers ran (ADR-185: a count shown to the user is a claim — exact,
        or absent). Steps that never got a measurement keep for_each_max.
        """
        message = interaction._build_confirmation_message(
            steps=[
                {"tool_name": "send_email_tool", "for_each_max": 10, "item_count": 1},
                {"tool_name": "create_event_tool", "for_each_max": 3},
            ],
            total_affected=4,
            user_language="en",
        )

        assert "send_email_tool: 1 item\n" in message
        assert "create_event_tool: 3 items\n" in message

    @pytest.mark.parametrize("language", ["fr", "en", "es", "de", "it", "zh-CN"])
    def test_steps_past_five_close_on_the_language_s_own_and_more(
        self, interaction, language: str
    ) -> None:
        """The line used to read « - ... +2 more » in every language: an ASCII
        ellipsis, English word order, and in Chinese « +2 更多 »."""
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": f"send_email_tool_{i}", "for_each_max": 1} for i in range(7)],
            total_affected=7,
            user_language=language,
        )

        and_more = HitlMessages.get_for_each_confirm_translations(language)["and_more"]
        assert f"- {and_more.format(count=2)}\n" in message
        assert "..." not in message

    def test_a_long_preview_value_is_clipped_on_a_word(self, interaction) -> None:
        """One clip for every sentence a person reads (``clip_on_word``): the
        preview used to cut mid-word, a separator left before the ellipsis."""
        value = "Quarterly planning, budget review, and roadmap, for next year"
        section = interaction._build_item_previews_section(
            item_previews=[{"subject": value}],
            total_affected=1,
            translations=HitlMessages.get_for_each_confirm_translations("en"),
            user_language="en",
        )

        # The old slice left « …roadmap, f… »: a word cut and a comma before it.
        assert "- Quarterly planning, budget review, and roadmap…\n" in section

    @pytest.mark.parametrize(
        ("tool_name", "said"),
        [
            ("send_email_tool", "This action will send **2** items."),
            ("create_event_tool", "This action will create **2** items."),
            ("update_contact_tool", "This action will update **2** items."),
            ("modify_label_tool", "This action will update **2** items."),
            ("delete_contact_tool", "This action will delete **2** items."),
            ("remove_label_tool", "This action will delete **2** items."),
            ("archive_email_tool", "This action will affect **2** items."),
            (None, "This action will affect **2** items."),
        ],
    )
    def test_the_question_states_the_act_the_tool_names(
        self, interaction, tool_name: str | None, said: str
    ) -> None:
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": tool_name, "is_mutation": True}],
            total_affected=2,
            user_language="en",
        )

        assert f"\n{said}\n" in message

    def test_with_no_step_named_the_question_claims_no_act(self, interaction) -> None:
        message = interaction._build_confirmation_message(
            steps=[], total_affected=2, user_language="en"
        )

        assert "This action will affect **2** items." in message

    @pytest.mark.parametrize(
        ("language", "said"),
        [
            ("fr", "Cette action va consulter **50** éléments, sans rien modifier."),
            ("en", "This action will read **50** items and change nothing."),
            ("es", "Esta acción va a consultar **50** elementos, sin modificar nada."),
            ("de", "Diese Aktion wird **50** Elemente abrufen, ohne etwas zu ändern."),
            ("it", "Questa azione consulterà **50** elementi, senza modificare nulla."),
            ("zh-CN", "此操作将查看 **50** 个项目，不会更改任何内容。"),
        ],
    )
    def test_a_loop_that_only_reads_says_it_changes_nothing(
        self, interaction, language: str, said: str
    ) -> None:
        """A read is confirmed from a number of items on: the question said « Cette
        action va affecter 50 éléments » of fifty documents it was about to read (a
        real turn, 2026-12-25)."""
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "read_records_tool", "is_mutation": False}],
            total_affected=50,
            user_language=language,
        )

        assert said in message

    def test_a_read_whose_tool_s_name_holds_a_verb_is_still_a_read(self, interaction) -> None:
        """What a tool does is the catalogue's word, never its name's."""
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "list_sent_emails_tool", "is_mutation": False}],
            total_affected=12,
            user_language="en",
        )

        assert "This action will read **12** items and change nothing." in message

    def test_steps_that_do_different_things_are_not_one_act(self, interaction) -> None:
        """Five e-mails and three events read « send 8 items »: the first step's act
        was said of them all."""
        message = interaction._build_confirmation_message(
            steps=[
                {"tool_name": "send_email_tool", "item_count": 5},
                {"tool_name": "create_event_tool", "item_count": 3},
            ],
            total_affected=8,
            user_language="en",
        )

        assert "This action will affect **8** items." in message
        assert "send_email_tool: 5 items\n" in message
        assert "create_event_tool: 3 items\n" in message

    def test_the_german_verb_closes_its_sentence(self, interaction) -> None:
        """A verb set between two shared pieces read « wird senden 10 Elemente »."""
        message = interaction._build_confirmation_message(
            steps=[{"tool_name": "send_email_tool", "is_mutation": True}],
            total_affected=10,
            user_language="de",
        )

        assert "Diese Aktion wird **10** Elemente senden." in message

    def test_build_metadata_chunk(self, interaction) -> None:
        """Test building metadata chunk for HITL response."""
        context = {
            "steps": [{"tool_name": "send_email_tool", "for_each_max": 10}],
            "total_affected": 10,
            "plan_id": "test_plan_123",
        }

        metadata = interaction.build_metadata_chunk(
            context=context,
            message_id="msg_123",
            conversation_id="conv_456",
            registry_ids=["contact_1", "contact_2"],
        )

        assert metadata["message_id"] == "msg_123"
        assert metadata["conversation_id"] == "conv_456"
        assert metadata["total_affected"] == 10
        assert metadata["plan_id"] == "test_plan_123"
        assert metadata["severity"] == "warning"
        assert len(metadata["action_requests"]) == 1
        assert metadata["action_requests"][0]["type"] == "for_each_confirmation"


class TestForEachConfirmationInteractionStream:
    """Tests for ForEachConfirmationInteraction streaming."""

    @pytest.fixture
    def interaction(self):
        """Create a ForEachConfirmationInteraction instance."""
        from unittest.mock import Mock

        from src.domains.agents.services.hitl.interactions.for_each_confirmation import (
            ForEachConfirmationInteraction,
        )

        mock_generator = Mock()
        return ForEachConfirmationInteraction(question_generator=mock_generator)

    @pytest.mark.asyncio
    async def test_generate_question_stream(self, interaction) -> None:
        """Test streaming question generation."""
        context = {
            "steps": [{"tool_name": "send_email_tool", "for_each_max": 5}],
            "total_affected": 5,
            "plan_id": "test_plan",
        }

        tokens = []
        async for token in interaction.generate_question_stream(
            context=context,
            user_language="en",
        ):
            tokens.append(token)

        # Should have multiple tokens (word by word)
        assert len(tokens) > 0

        # Reconstruct message
        message = "".join(tokens)
        assert "Bulk Operation Confirmation" in message
        assert "5" in message

    @pytest.mark.asyncio
    async def test_generate_question_stream_french(self, interaction) -> None:
        """Test streaming question generation in French."""
        context = {
            "steps": [{"tool_name": "create_event_tool", "for_each_max": 3}],
            "total_affected": 3,
            "plan_id": "test_plan_fr",
        }

        tokens = []
        async for token in interaction.generate_question_stream(
            context=context,
            user_language="fr",
        ):
            tokens.append(token)

        message = "".join(tokens)
        assert "Confirmation" in message
        assert "3" in message

"""Local anchoring of interests (P9) + skill nudge rule (P13) — Lot 6.

P9: when a city is resolved and the flag is on, the topic an interest is searched
with carries a localized "near {city} this week" suffix, so what is found is locally
actionable. It is appended ONCE, by the story finder, so every source searches the
same words (``test_story_finder.py`` pins that the search is asked the anchored topic).
P13: prompt-driven meeting-prep nudge.
"""

import pytest

from src.domains.interests.helpers import LOCALITY_SUFFIX_TEMPLATES, anchor_topic_locally
from src.domains.interests.services.content_sources.base import StoryRequest


@pytest.mark.unit
class TestAnchorTopicLocally:
    def test_identity_without_locality(self):
        assert anchor_topic_locally("jazz", "fr", None) == "jazz"

    def test_appends_localized_suffix(self):
        assert anchor_topic_locally("jazz", "fr", "Lyon") == "jazz près de Lyon cette semaine"
        assert anchor_topic_locally("jazz", "en-US", "Lyon") == "jazz near Lyon this week"

    def test_all_supported_languages_have_suffix(self):
        for lang in ("fr", "en", "es", "de", "it", "zh-CN"):
            assert "{locality}" in LOCALITY_SUFFIX_TEMPLATES[lang], lang


@pytest.mark.unit
class TestStoryRequestLocality:
    def test_a_search_carries_no_city_unless_one_was_resolved(self):
        from datetime import UTC, datetime

        request = StoryRequest(
            interest_id="i",
            topic="jazz",
            user_id="u",
            user_language="fr",
            now=datetime(2026, 9, 28, tzinfo=UTC),
        )
        assert request.locality is None


@pytest.mark.unit
class TestSkillNudgeRule:
    def test_the_meeting_prep_nudge_is_in_the_decision_prompt(self):
        """The rule, not its number: the numbered appendix was merged into the
        tiers (2026-12-08), and its example is English like every other."""
        from src.domains.agents.prompts.prompt_loader import load_prompt

        content = load_prompt("heartbeat_decision_prompt")
        assert "prepare this meeting" in content

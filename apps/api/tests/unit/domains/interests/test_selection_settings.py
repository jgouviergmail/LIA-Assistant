"""Tests for the interest draw's settings wiring (ADR-131, ADR-407)."""

from src.core.config import settings
from src.domains.interests.selection import SelectionConfig


class TestInterestSubjectSettings:
    """The draw's settings exist, are typed, and carry the calibrated defaults."""

    def test_selection_mode_default(self) -> None:
        assert settings.interest_selection_mode in ("uniform", "subject_rarity")

    def test_numeric_settings_exist_with_sane_bounds(self) -> None:
        assert 0.0 <= settings.interest_subject_rarity_gamma <= 3.0
        assert 0.0 <= settings.interest_intra_subject_rarity_gamma <= 3.0
        assert 0.0 <= settings.interest_subject_size_exponent <= 1.0
        assert 0.0 <= settings.interest_score_heat_exponent <= 3.0
        assert 0.0 <= settings.interest_return_cooldown_fraction <= 1.0
        assert 12 <= settings.interest_per_topic_cooldown_hours <= 168
        assert 7 <= settings.interest_rarity_lookback_days <= 90
        assert 5 <= settings.interest_subject_recluster_interval_minutes <= 240
        assert 0 <= settings.interest_subject_recluster_full_hour <= 23
        assert 1 <= settings.interest_subject_recluster_batch_size <= 500
        assert 0.90 <= settings.interest_merge_similarity_threshold <= 0.99
        assert 0 <= settings.interest_sources_max_links <= 10
        assert 20 <= settings.interest_subject_max_length <= 200

    def test_the_tellings_tunables_are_settings_an_operator_can_reach(self) -> None:
        """What a notification reads and how long its parts are: settings, never constants."""
        fields = type(settings).model_fields
        for name in (
            "interest_story_search_count",
            "interest_recent_tellings_shown",
            "interest_opening_exchanges",
            "interest_opening_exchange_chars",
            "interest_push_title_max_chars",
        ):
            assert name in fields, name
        # Brave's news endpoint answers 50 results at most.
        assert 5 <= settings.interest_story_search_count <= 50
        assert 0 <= settings.interest_recent_tellings_shown <= 10
        assert 0 <= settings.interest_opening_exchanges <= 20
        assert 80 <= settings.interest_opening_exchange_chars <= 2000
        assert 20 <= settings.interest_push_title_max_chars <= 120

    def test_the_draw_reads_every_one_of_its_settings(self) -> None:
        """A setting the draw's config does not carry would be a switch wired to nothing."""
        config = SelectionConfig.from_settings(settings)
        assert config.subject_rarity_gamma == settings.interest_subject_rarity_gamma
        assert config.intra_subject_rarity_gamma == settings.interest_intra_subject_rarity_gamma
        assert config.lookback_days == settings.interest_rarity_lookback_days
        assert config.subject_size_exponent == settings.interest_subject_size_exponent
        assert config.score_heat_exponent == settings.interest_score_heat_exponent
        assert config.return_cooldown_fraction == settings.interest_return_cooldown_fraction
        assert config.topic_cooldown_floor_hours == settings.interest_per_topic_cooldown_hours

    def test_job_id_constants(self) -> None:
        from src.core.constants import (
            SCHEDULER_JOB_INTEREST_SUBJECT_FULL,
            SCHEDULER_JOB_INTEREST_SUBJECT_STALE,
        )

        assert SCHEDULER_JOB_INTEREST_SUBJECT_STALE == "interest_subject_stale"
        assert SCHEDULER_JOB_INTEREST_SUBJECT_FULL == "interest_subject_full"

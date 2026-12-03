"""Stream projections preserve uncertainty and keep provider kinds separate."""

from datetime import date

import pytest

from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.cinema import choose_trailer
from src.domains.media.stream_details import series_detail_from
from src.domains.media.stream_projection import stream_page_from
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit


def test_inconsistent_provider_total_is_unknown() -> None:
    page = stream_page_from(
        {"results": [{"id": 42, "name": "Series"}], "total_results": 0}, kind="tv", language="fr"
    )
    assert len(page.works) == 1
    assert page.total is None


def test_series_has_first_air_date_without_inventing_episode_duration() -> None:
    detail = series_detail_from(
        {
            "id": 42,
            "name": "A",
            "first_air_date": "2020-03-01",
            "origin_country": ["GB"],
            "original_language": "en",
            "episode_run_time": [],
            "last_episode_to_air": {"runtime": 48},
            "number_of_seasons": 2,
            "number_of_episodes": 12,
            "created_by": [{"name": "Creator"}],
        },
        country="FR",
        language="fr",
    )
    assert detail.work.ref == WorkRef(kind="tv", tmdb_id=42)
    assert detail.work.release_date == date(2020, 3, 1)
    assert detail.work.origin_countries == ("GB",)
    assert detail.runtime_minutes is None
    assert detail.episode_runtime_minutes is None
    assert detail.last_episode_runtime_minutes == 48
    assert detail.creators[0].name == "Creator"


def test_classification_is_exactly_regional_and_overview_states_fallback_language() -> None:
    detail = series_detail_from(
        {
            "id": 42,
            "name": "A",
            "content_ratings": {"results": [{"iso_3166_1": "GB", "rating": "18"}]},
            "translations": {
                "translations": [{"iso_639_1": "en", "data": {"overview": "An English synopsis"}}]
            },
        },
        country="FR",
        language="fr",
    )
    assert detail.certification is None
    assert detail.work.overview_language == "en"
    assert detail.work.overview == "An English synopsis"


def test_stream_requires_official_trailer_but_cinema_keeps_its_policy() -> None:
    video = {"site": "YouTube", "key": "abcdefghijk", "type": "Trailer", "official": False}
    assert choose_trailer([video], "fr") is not None
    assert choose_trailer([video], "fr", official_only=True) is None


@pytest.mark.parametrize(
    "payload", [{}, {"results": None}, {"results": [{}]}, {"results": [{"id": True, "name": "A"}]}]
)
def test_an_unreadable_page_never_proves_an_empty_cohort(payload: dict[str, object]) -> None:
    with pytest.raises(TmdbError):
        stream_page_from(payload, kind="tv", language="fr")


def test_page_says_its_rejections_and_never_guesses_total() -> None:
    page = stream_page_from(
        {"results": [{"id": 42, "name": "A", "genre_ids": [18, True, -1]}, {}]},
        kind="tv",
        language="fr",
    )
    assert len(page.works) == 1 and page.rejected == 1
    assert page.total is None
    assert page.works[0].genre_ids == (18,)


def test_valid_empty_page_has_no_rejected_candidates() -> None:
    page = stream_page_from({"results": [], "total_results": 0}, kind="tv", language="fr")
    assert page.works == () and page.rejected == 0 and page.total == 0


def test_huge_source_number_is_unreadable_instead_of_crashing_the_projection() -> None:
    page = stream_page_from(
        {"results": [{"id": 42, "name": "A", "popularity": 10**400}]}, kind="tv", language="fr"
    )
    assert page.works[0].popularity is None


def test_missing_numeric_facts_stay_unknown_but_explicit_zero_is_preserved() -> None:
    page = stream_page_from(
        {
            "results": [
                {"id": 1, "name": "Unknown"},
                {"id": 2, "name": "Unrated", "vote_count": 0, "popularity": 0},
            ]
        },
        kind="tv",
        language="fr",
    )
    unknown, unrated = page.works
    assert unknown.vote_count is None and unknown.popularity is None
    assert unrated.vote_count == 0 and unrated.popularity == 0


def test_variable_episode_lengths_are_not_presented_as_one_typical_duration() -> None:
    detail = series_detail_from(
        {"id": 42, "name": "A", "episode_run_time": [24, 48]}, country="FR", language="fr"
    )
    assert detail.episode_runtime_minutes is None

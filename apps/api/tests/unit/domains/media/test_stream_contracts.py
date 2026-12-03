"""Stream identities and observation envelopes reject ambiguous or stale facts."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from src.core.config.media import MediaSettings
from src.core.constants import MEDIA_STREAM_RETENTION_SECONDS_DEFAULT, MEDIA_TMDB_LIST_TTL_SECONDS
from src.domains.media.stream_models import (
    Availability,
    Observation,
    StreamQuery,
    StreamSnapshot,
    StreamWork,
)
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit
STAMP = datetime(2026, 12, 1, 10, tzinfo=UTC)


def test_private_search_retention_cannot_exceed_the_published_day() -> None:
    with pytest.raises(ValidationError):
        MediaSettings(media_stream_retention_seconds=MEDIA_STREAM_RETENTION_SECONDS_DEFAULT + 1)


def test_same_number_keeps_movie_and_series_distinct_after_json_round_trip() -> None:
    film = WorkRef(kind="movie", tmdb_id=123)
    series = WorkRef(kind="tv", tmdb_id=123)
    assert film != series
    assert {film.key, series.key} == {"movie:123", "tv:123"}
    assert WorkRef.model_validate_json(film.model_dump_json()) == film
    assert WorkRef.model_validate_json(series.model_dump_json()) == series


@pytest.mark.parametrize("identifier", [True, False, 0, -1, "123", 1.5, 2**31])
def test_identity_rejects_values_that_would_alias_or_fail_persistence(identifier: object) -> None:
    with pytest.raises(ValidationError):
        WorkRef.model_validate({"kind": "movie", "tmdb_id": identifier})


@pytest.mark.parametrize("kind", ["series", "film", "person", "", None])
def test_wire_identity_never_guesses_a_kind(kind: object) -> None:
    with pytest.raises(ValidationError):
        WorkRef.model_validate({"kind": kind, "tmdb_id": 42})


def test_republication_cannot_renew_an_observation() -> None:
    deadline = STAMP + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS)
    observed = Observation(observed_at=STAMP, expires_at=deadline)
    copied = Observation.model_validate_json(observed.model_dump_json())
    assert copied.is_fresh(deadline - timedelta(microseconds=1))
    assert not copied.is_fresh(deadline)
    assert not copied.is_fresh(STAMP - timedelta(microseconds=1))
    assert copied.expires_at == deadline


@pytest.mark.parametrize("seconds", [0, -1, MEDIA_TMDB_LIST_TTL_SECONDS + 1])
def test_cache_cannot_extend_or_invert_observation_envelope(seconds: int) -> None:
    with pytest.raises(ValidationError):
        Observation(observed_at=STAMP, expires_at=STAMP + timedelta(seconds=seconds))


def test_observation_rejects_naive_time() -> None:
    with pytest.raises(ValidationError):
        Observation(observed_at=STAMP.replace(tzinfo=None), expires_at=STAMP)


@pytest.mark.parametrize("rating", [float("nan"), float("inf"), -1.0, 10.1])
def test_non_finite_or_impossible_rating_never_enters_ranking(rating: float) -> None:
    with pytest.raises(ValidationError):
        StreamWork(ref=WorkRef(kind="movie", tmdb_id=1), title="A", vote_average=rating)


def test_region_and_language_remain_independent() -> None:
    query = StreamQuery(country="gb", language="fr")
    assert query.country == "GB"
    assert query.language == "fr"
    assert StreamQuery(country="CN", language="fr").country == "CN"


@pytest.mark.parametrize("country", ["", "XX", "FRA", "FR|GB"])
def test_undeclared_country_is_not_replaced_by_a_default(country: str) -> None:
    with pytest.raises(ValidationError):
        StreamQuery(country=country, language="en")


def test_admission_settings_refuse_more_builders_than_http_places() -> None:
    with pytest.raises(ValidationError):
        MediaSettings(media_stream_builders_max=3, media_stream_http_inflight_max=2)


def test_admission_settings_refuse_lease_longer_than_active_lifetime() -> None:
    with pytest.raises(ValidationError):
        MediaSettings(media_stream_build_max_seconds=10, media_stream_owner_lease_seconds=15)


@pytest.mark.parametrize(
    "field,value", [("vote_average", True), ("popularity", True), ("popularity", float("nan"))]
)
def test_source_numbers_do_not_accept_boolean_or_nan(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        StreamWork.model_validate(
            {"ref": {"kind": "movie", "tmdb_id": 1}, "title": "A", field: value}
        )


def test_negative_dependency_limits_generation_freshness_without_renewal() -> None:
    old = STAMP - timedelta(hours=3) + timedelta(seconds=1)
    empty = Observation(observed_at=old, expires_at=STAMP + timedelta(seconds=1))
    snapshot = StreamSnapshot(
        generation="epoch:1", country="FR", language="fr", published_at=STAMP, dependencies=(empty,)
    )
    copied = StreamSnapshot.model_validate_json(snapshot.model_dump_json())
    assert copied.fresh_until == STAMP + timedelta(seconds=1)
    assert copied.is_fresh(STAMP)
    assert not copied.is_fresh(STAMP + timedelta(seconds=1))


def test_generation_cannot_claim_freshness_with_no_observation_or_a_future_one() -> None:
    empty = StreamSnapshot(generation="epoch:1", country="FR", language="fr", published_at=STAMP)
    assert not empty.is_fresh(STAMP)
    future = Observation(
        observed_at=STAMP + timedelta(seconds=1), expires_at=STAMP + timedelta(hours=1)
    )
    observed = StreamSnapshot(
        generation="epoch:2",
        country="FR",
        language="fr",
        published_at=STAMP,
        dependencies=(future,),
    )
    assert not observed.is_fresh(STAMP)


@pytest.mark.parametrize("foreign_region", [False, True])
def test_snapshot_rejects_duplicate_identity_or_foreign_regional_offer(
    foreign_region: bool,
) -> None:
    ref = WorkRef(kind="movie", tmdb_id=1)
    availability = Availability(
        ref=ref,
        country="GB" if foreign_region else "FR",
        observed_at=STAMP,
        expires_at=STAMP + timedelta(hours=3),
    )
    work = StreamWork(ref=ref, title="A", availability=availability)
    with pytest.raises(ValidationError):
        StreamSnapshot(
            generation="epoch:1",
            country="FR",
            language="fr",
            published_at=STAMP,
            works=(work,) if foreign_region else (work, work),
        )

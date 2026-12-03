"""One cached Stream selection for home and Tonight; no source warming or invented access."""

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.core.config import settings
from src.domains.media import stream_tonight
from src.domains.media.stream_models import Observation, WatchOffer
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.stream_preferences import StreamPreferenceValues
from tests.unit.domains.media.test_stream_selection import STAMP, TODAY, _snapshot, _work

pytestmark = pytest.mark.unit


def test_typed_kept_identity_wins_within_each_kind_without_cross_kind_collision() -> None:
    film = _work(42, popularity=1)
    series = _work(42, "tv", popularity=2)
    other_film = _work(7, popularity=100)
    other_series = _work(8, "tv", popularity=100)
    result = stream_tonight.pick_stream_tonight(
        _snapshot(other_film, other_series, film, series),
        kept_refs=[film.ref],
        preferences=StreamPreferenceValues(),
        now=STAMP,
        today=TODAY,
    )
    assert [pick.work.ref for pick in result.picks] == [film.ref, other_series.ref]
    assert [pick.source for pick in result.picks] == ["kept", "selection"]
    assert result.state == "used" and result.complete


def test_platforms_are_exact_in_region_and_modes_not_subscriptions() -> None:
    film = _work(1)
    assert film.availability is not None
    rental = film.model_copy(
        update={
            "availability": film.availability.model_copy(
                update={"offers": (WatchOffer(provider_id=8, monetization="rent"),)}
            )
        }
    )
    for preferences, candidate in [
        (StreamPreferenceValues(favorite_stream_platforms=[PlatformKey.ARTE]), film),
        (StreamPreferenceValues(), rental),
    ]:
        result = stream_tonight.pick_stream_tonight(
            _snapshot(candidate),
            kept_refs=[film.ref],
            preferences=preferences,
            now=STAMP,
            today=TODAY,
        )
        assert result.state == "empty" and not result.picks


def test_empty_platform_preferences_mean_all_and_each_genre_namespace_is_independent() -> None:
    film = _work(1, genres=(18,))
    wrong_film = _work(2, genres=(35,), popularity=100)
    series = _work(3, "tv", genres=(35,))
    result = stream_tonight.pick_stream_tonight(
        _snapshot(wrong_film, film, series),
        kept_refs=[],
        preferences=StreamPreferenceValues(favorite_stream_movie_genres=[18]),
        now=STAMP,
        today=TODAY,
    )
    assert [pick.work.ref for pick in result.picks] == [film.ref, series.ref]


def test_preferred_platform_admits_its_declared_regional_offer() -> None:
    result = stream_tonight.pick_stream_tonight(
        _snapshot(_work(1)),
        kept_refs=[],
        preferences=StreamPreferenceValues(favorite_stream_platforms=[PlatformKey.NETFLIX]),
        now=STAMP,
        today=TODAY,
    )
    assert len(result.picks) == 1


def test_default_kind_view_and_credibility_are_actually_consumed() -> None:
    weak = _work(1, "tv", popularity=1000, votes=settings.media_stream_min_votes - 1)
    old = _work(2, "tv", day=TODAY.replace(year=TODAY.year - 3))
    film = _work(3)
    answer = stream_tonight.pick_stream_tonight(
        _snapshot(weak, old, film),
        kept_refs=[],
        preferences=StreamPreferenceValues(stream_kind="tv", stream_view="recent"),
        now=STAMP,
        today=TODAY,
    )
    assert not answer.picks


@pytest.mark.parametrize("later", [timedelta(hours=3), timedelta(hours=4), -timedelta(seconds=1)])
def test_expiry_equality_and_future_observations_never_offer_a_pick(later: timedelta) -> None:
    result = stream_tonight.pick_stream_tonight(
        _snapshot(_work(1)),
        kept_refs=[],
        preferences=StreamPreferenceValues(),
        now=STAMP + later,
        today=TODAY,
    )
    assert result.state == "stale" and not result.picks


def test_negative_dependencies_expire_the_selection_and_partial_reads_remain_partial() -> None:
    snapshot = _snapshot(_work(1)).model_copy(
        update={
            "failed_sources": ("tv:arte",),
            "dependencies": (
                Observation(observed_at=STAMP, expires_at=STAMP + timedelta(seconds=1)),
            ),
        }
    )
    result = stream_tonight.pick_stream_tonight(
        snapshot, kept_refs=[], preferences=StreamPreferenceValues(), now=STAMP, today=TODAY
    )
    assert result.picks and not result.complete
    assert result.fresh_until == STAMP + timedelta(seconds=1)
    result = stream_tonight.pick_stream_tonight(
        snapshot,
        kept_refs=[],
        preferences=StreamPreferenceValues(),
        now=STAMP + timedelta(seconds=1),
        today=TODAY,
    )
    assert not result.picks and result.state == "stale"


async def test_cache_only_read_has_no_preparation_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    cache = AsyncMock()
    cache.get.return_value = None
    monkeypatch.setattr(stream_tonight, "get_redis_cache", AsyncMock(return_value=cache))
    result = await stream_tonight.read_stream_tonight(
        code="FR",
        language="fr",
        now=STAMP,
        today=TODAY,
        kept_refs=[],
        preferences=StreamPreferenceValues(),
    )
    assert result.state == "not_prepared"
    cache.set.assert_not_called()
    cache.eval.assert_not_called()
    cache.get.assert_awaited_once()


async def test_cache_outage_is_not_empty_and_calls_no_other_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        stream_tonight, "get_redis_cache", AsyncMock(side_effect=RedisConnectionError())
    )
    result = await stream_tonight.read_stream_tonight(
        code="FR",
        language="fr",
        now=STAMP,
        today=TODAY,
        kept_refs=[],
        preferences=StreamPreferenceValues(),
    )
    assert result.state == "unavailable" and not result.picks


async def test_cache_wait_is_charged_against_the_source_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _snapshot(_work(1)).model_copy(
        update={
            "dependencies": (
                Observation(observed_at=STAMP, expires_at=STAMP + timedelta(seconds=1)),
            )
        }
    )
    ticks = iter([100.0, 102.0])
    monkeypatch.setattr(stream_tonight, "monotonic", lambda: next(ticks), raising=False)
    monkeypatch.setattr(stream_tonight, "get_redis_cache", AsyncMock(return_value=AsyncMock()))
    monkeypatch.setattr(stream_tonight, "read_snapshot", AsyncMock(return_value=snapshot))
    result = await stream_tonight.read_stream_tonight(
        code="FR",
        language="fr",
        now=STAMP,
        today=TODAY,
        kept_refs=[],
        preferences=StreamPreferenceValues(),
    )
    assert result.state == "stale" and not result.picks


def test_unknown_votes_are_not_credible_but_explicitly_kept_work_needs_no_rating() -> None:
    work = _work(1).model_copy(update={"vote_count": None})
    result = stream_tonight.pick_stream_tonight(
        _snapshot(work), kept_refs=[], preferences=StreamPreferenceValues(), now=STAMP, today=TODAY
    )
    assert not result.picks
    result = stream_tonight.pick_stream_tonight(
        _snapshot(work),
        kept_refs=[work.ref],
        preferences=StreamPreferenceValues(),
        now=STAMP,
        today=TODAY,
    )
    assert result.picks[0].source == "kept"

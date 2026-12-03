"""Regional offers are observed facts, never inferred from discovery or another region."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.constants import MEDIA_TMDB_LIST_TTL_SECONDS
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.stream_offers import availability_from
from src.domains.media.stream_platforms import PlatformKey, admitted_platforms
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit
STAMP = datetime(2026, 12, 1, 10, tzinfo=UTC)
REF = WorkRef(kind="tv", tmdb_id=99288)


def test_country_normalization_happens_before_selecting_the_provider_region() -> None:
    value = availability_from(
        {"results": {"FR": {"ads": [{"provider_id": 236}]}}},
        ref=REF,
        country="fr",
        observed_at=STAMP,
    )
    assert value.country == "FR" and value.offers[0].provider_id == 236


def test_observed_france_free_offer_is_not_a_subscription() -> None:
    # Minimal public facts measured in the 2026-11-30 provider experiment.
    payload = {
        "id": 99288,
        "results": {
            "FR": {
                "link": "https://www.themoviedb.org/tv/99288/watch?locale=FR",
                "ads": [{"provider_id": 236, "provider_name": "France TV"}],
                "flatrate": [{"provider_id": 119}, {"provider_id": 381}],
            }
        },
    }
    observed = availability_from(payload, ref=REF, country="FR", observed_at=STAMP)
    offers = {item.platform: item for item in admitted_platforms(REF, observed)}
    assert offers[PlatformKey.FRANCE].monetizations == ("ads",)
    assert offers[PlatformKey.PRIME].monetizations == ("flatrate",)
    assert observed.observed_at == STAMP
    assert observed.expires_at == STAMP + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS)


@pytest.mark.parametrize("results", [{}, {"GB": {"flatrate": [{"provider_id": 8}]}}])
def test_missing_region_is_verified_empty_not_a_fallback(results: dict[str, object]) -> None:
    observed = availability_from(
        {"id": REF.tmdb_id, "results": results}, ref=REF, country="CN", observed_at=STAMP
    )
    assert observed.offers == () and observed.country == "CN"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"results": None},
        {"results": []},
        {"results": {"FR": None}},
        {"results": {"FR": {"flatrate": None}}},
        {"results": {"FR": {"ads": [{"provider_id": True}]}}},
        {"id": 123, "results": {}},
    ],
)
def test_malformed_success_cannot_be_a_negative_observation(payload: dict[str, object]) -> None:
    with pytest.raises(TmdbError) as error:
        availability_from(payload, ref=REF, country="FR", observed_at=STAMP)
    assert error.value.reason == "unreadable"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.themoviedb.org.evil/tv/99288/watch",
        "javascript:alert(1)",
        "https://user@www.themoviedb.org/tv/99288/watch",
        "https://www.themoviedb.org/movie/99288/watch",
        "https://www.themoviedb.org/tv/123/watch",
        "https://www.themoviedb.org:444/tv/99288/watch",
    ],
)
def test_watch_link_cannot_leave_its_origin_or_identity(url: str) -> None:
    observed = availability_from(
        {"results": {"FR": {"link": url}}}, ref=REF, country="FR", observed_at=STAMP
    )
    assert observed.url is None

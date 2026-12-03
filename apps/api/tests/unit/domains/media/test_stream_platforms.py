"""Provider admission reads exact region, identity and monetization tuples."""

from datetime import UTC, datetime, timedelta

import pytest

from src.domains.media import stream_platforms
from src.domains.media.stream_models import Availability, WatchOffer
from src.domains.media.stream_platforms import PlatformKey, admitted_platforms, platform_ids
from src.domains.media.works import WorkRef
from src.infrastructure.startup.errors import StartupCompletenessError
from src.infrastructure.startup.registries import _validate_media_registries

pytestmark = pytest.mark.unit
STAMP = datetime(2026, 12, 1, 10, tzinfo=UTC)
REF = WorkRef(kind="tv", tmdb_id=99288)


def test_missing_brand_stops_the_actual_media_boot_step(monkeypatch: pytest.MonkeyPatch) -> None:
    incomplete = {
        key: value
        for key, value in stream_platforms.STREAM_PLATFORMS.items()
        if key != PlatformKey.FRANCE
    }
    monkeypatch.setattr(stream_platforms, "STREAM_PLATFORMS", incomplete)
    with pytest.raises(StartupCompletenessError):
        _validate_media_registries()


def _availability(country: str, offers: tuple[WatchOffer, ...]) -> Availability:
    return Availability(
        ref=REF,
        country=country,
        observed_at=STAMP,
        expires_at=STAMP + timedelta(hours=3),
        offers=offers,
    )


@pytest.mark.parametrize(
    "country,expected", [("FR", 119), ("IT", 119), ("ES", 119), ("GB", 9), ("DE", 9), ("US", 9)]
)
def test_prime_identifiers_are_regional(country: str, expected: int) -> None:
    ids = platform_ids(PlatformKey.PRIME, country)
    assert expected in ids and 2100 in ids
    assert ({9, 119} - {expected}).isdisjoint(ids)


def test_discover_cannot_turn_france_tv_ads_into_a_subscription() -> None:
    raw = _availability(
        "FR",
        (
            WatchOffer(provider_id=236, monetization="ads"),
            WatchOffer(provider_id=119, monetization="flatrate"),
            WatchOffer(provider_id=381, monetization="flatrate"),
        ),
    )
    result = {offer.platform: offer for offer in admitted_platforms(REF, raw)}
    assert set(result) == {PlatformKey.FRANCE, PlatformKey.PRIME, PlatformKey.CANAL}
    assert result[PlatformKey.FRANCE].monetizations == ("ads",)
    rejected = _availability("FR", (WatchOffer(provider_id=236, monetization="flatrate"),))
    assert admitted_platforms(REF, rejected) == ()


def test_brand_variants_merge_without_inventing_free_access() -> None:
    raw = _availability(
        "FR",
        (
            WatchOffer(provider_id=8, monetization="flatrate"),
            WatchOffer(provider_id=1796, monetization="flatrate"),
            WatchOffer(provider_id=8, monetization="free"),
        ),
    )
    admitted = admitted_platforms(REF, raw)
    assert len(admitted) == 1
    assert admitted[0].platform == PlatformKey.NETFLIX
    assert admitted[0].provider_ids == (8, 1796)
    assert admitted[0].monetizations == ("flatrate",)


@pytest.mark.parametrize(
    "provider,mode",
    [
        (119, "rent"),
        (119, "buy"),
        (2400, "flatrate"),
        (2535, "flatrate"),
        (350, "buy"),
        (234, "flatrate"),
    ],
)
def test_paid_channels_and_wrong_modes_never_enter_selection(provider: int, mode: str) -> None:
    raw = _availability(
        "FR", (WatchOffer.model_validate({"provider_id": provider, "monetization": mode}),)
    )
    assert admitted_platforms(REF, raw) == ()


def test_matching_numeric_id_cannot_borrow_the_other_kinds_offers() -> None:
    raw = _availability("FR", (WatchOffer(provider_id=236, monetization="ads"),))
    with pytest.raises(ValueError, match="identity"):
        admitted_platforms(WorkRef(kind="movie", tmdb_id=REF.tmdb_id), raw)

"""Provider references enrich brands but cannot prove or disprove an offer."""

import pytest

from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.stream_references import project_platforms, provider_reference

pytestmark = pytest.mark.unit


def test_absent_france_provider_stays_declared_and_names_never_change_membership() -> None:
    reference = provider_reference(
        {
            "results": [
                {"provider_id": 119, "provider_name": "Renamed", "logo_path": "/a.jpg"},
                {"provider_id": 2400, "provider_name": "Prime Video", "logo_path": "/b.jpg"},
            ]
        }
    )
    projected = project_platforms("FR", {"movie": reference, "tv": None})
    assert len(projected.platforms) == len(PlatformKey)
    prime = next(p for p in projected.platforms if p.key == PlatformKey.PRIME)
    france = next(p for p in projected.platforms if p.key == PlatformKey.FRANCE)
    assert prime.provider_ids == (119, 2100)
    assert [v.provider_id for v in prime.variants] == [119]
    assert prime.variants[0].name == "Renamed"
    assert prime.variants[0].logo_url.startswith("/api/v1/media/images/")
    assert france.provider_ids == (236,) and not france.variants
    assert projected.sources == {"movie": "used", "tv": "unavailable"}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"results": None},
        {"results": [{"provider_id": True}]},
        {"results": [{"provider_id": 1, "provider_name": ""}]},
    ],
)
def test_unreadable_reference_is_not_a_valid_empty_inventory(payload: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        provider_reference(payload)


def test_valid_empty_reference_and_unsafe_logo_are_explicit() -> None:
    assert provider_reference({"results": []}).providers == ()
    ref = provider_reference(
        {
            "results": [
                {"provider_id": 9, "provider_name": "Prime", "logo_path": "https://evil/a.jpg"}
            ]
        }
    )
    result = project_platforms("GB", {"movie": ref, "tv": ref})
    assert (
        next(p for p in result.platforms if p.key == PlatformKey.PRIME).variants[0].logo_url is None
    )

"""Declared brands and exact regional provider/mode admission for Stream.

Provider inventories enrich display names; absence there never removes a
declared provider. Only a work's regional offers prove membership.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.infrastructure.startup.errors import StartupCompletenessError

if TYPE_CHECKING:
    from src.domains.media.stream_models import Availability
    from src.domains.media.works import WorkRef

type Monetization = Literal["flatrate", "free", "ads", "rent", "buy"]


class PlatformKey(StrEnum):
    """Stable user-facing choices, independent of provider display-name changes."""

    NETFLIX = "netflix"
    CANAL = "canal"
    PRIME = "prime"
    DISNEY = "disney"
    APPLE = "apple"
    MAX = "max"
    ARTE = "arte"
    FRANCE = "france"


@dataclass(frozen=True, slots=True)
class StreamPlatform:
    """Provider IDs and admitted modes; names are display metadata, not predicates."""

    name: str
    provider_ids: frozenset[int]
    modes: frozenset[Monetization]
    country_ids: Mapping[str, frozenset[int]]


_SUBSCRIPTION: Final[frozenset[Monetization]] = frozenset({"flatrate"})
_FREE: Final[frozenset[Monetization]] = frozenset({"free", "ads"})
_NO_OVERRIDES: Final[Mapping[str, frozenset[int]]] = MappingProxyType({})
STREAM_PLATFORMS: Final[Mapping[PlatformKey, StreamPlatform]] = MappingProxyType(
    {
        PlatformKey.NETFLIX: StreamPlatform(
            "Netflix", frozenset({8, 1796}), _SUBSCRIPTION, _NO_OVERRIDES
        ),
        PlatformKey.CANAL: StreamPlatform("Canal+", frozenset({381}), _SUBSCRIPTION, _NO_OVERRIDES),
        PlatformKey.PRIME: StreamPlatform(
            "Prime Video",
            frozenset({9, 119, 2100}),
            _SUBSCRIPTION,
            MappingProxyType(
                {
                    **{code: frozenset({119, 2100}) for code in ("FR", "ES", "IT")},
                    **{code: frozenset({9, 2100}) for code in ("GB", "DE", "US")},
                }
            ),
        ),
        PlatformKey.DISNEY: StreamPlatform(
            "Disney+", frozenset({337}), _SUBSCRIPTION, _NO_OVERRIDES
        ),
        PlatformKey.APPLE: StreamPlatform(
            "Apple TV", frozenset({350}), _SUBSCRIPTION, _NO_OVERRIDES
        ),
        PlatformKey.MAX: StreamPlatform("HBO Max", frozenset({1899}), _SUBSCRIPTION, _NO_OVERRIDES),
        PlatformKey.ARTE: StreamPlatform("ARTE", frozenset({234}), _FREE, _NO_OVERRIDES),
        PlatformKey.FRANCE: StreamPlatform("France.tv", frozenset({236}), _FREE, _NO_OVERRIDES),
    }
)


class PlatformOffer(BaseModel):
    """All verified variants of one brand, shown once on a card."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    platform: PlatformKey = Field(description="Declared brand to which the offers belong.")
    provider_ids: tuple[int, ...] = Field(description="Exact provider IDs that matched.")
    monetizations: tuple[Monetization, ...] = Field(description="Exact access modes that matched.")


def assert_stream_platforms_complete() -> None:
    """Refuse startup if a declared brand has no usable admission rule."""
    if set(STREAM_PLATFORMS) != set(PlatformKey) or any(
        not spec.provider_ids or not spec.modes for spec in STREAM_PLATFORMS.values()
    ):
        raise StartupCompletenessError("Stream platform registry is incomplete")


def platform_ids(platform: PlatformKey, country: str) -> frozenset[int]:
    """Return declared IDs for the country, never names inferred from provider metadata."""
    spec = STREAM_PLATFORMS[platform]
    return spec.country_ids.get(country.upper(), spec.provider_ids)


def admitted_platforms(ref: WorkRef, availability: Availability) -> tuple[PlatformOffer, ...]:
    """Join an observed regional offer to an exact declared provider/mode rule.

    Args:
        ref: Typed work whose membership is being checked.
        availability: A successful regional observation; freshness is judged separately.

    Returns:
        One entry per admitted brand, retaining every verified variant.

    Raises:
        ValueError: The observation belongs to another identity.
    """
    if ref != availability.ref:
        raise ValueError("Availability identity does not match the requested work")
    admitted: list[PlatformOffer] = []
    for platform, spec in STREAM_PLATFORMS.items():
        ids = platform_ids(platform, availability.country)
        matches = [
            offer
            for offer in availability.offers
            if offer.provider_id in ids and offer.monetization in spec.modes
        ]
        if matches:
            admitted.append(
                PlatformOffer(
                    platform=platform,
                    provider_ids=tuple(sorted({offer.provider_id for offer in matches})),
                    monetizations=tuple(sorted({offer.monetization for offer in matches})),
                )
            )
    return tuple(admitted)

"""Exact regional offers; the observation deadline belongs to the successful attempt."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Final
from urllib.parse import urlsplit

from src.core.config import settings
from src.core.constants import (
    MEDIA_CINEMA_TEXT_MAX_CHARS,
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TMDB_LIST_TTL_SECONDS,
)
from src.domains.connectors.clients.tmdb_client import REASON_UNREADABLE, TmdbClient, TmdbError
from src.domains.media.cinema_service import ensure_tmdb_available
from src.domains.media.countries import require_country
from src.domains.media.stream_models import Availability, WatchOffer
from src.domains.media.stream_platforms import Monetization
from src.domains.media.tmdb_observation_cache import read_observation, write_observation
from src.domains.media.tmdb_values import image_path, text, whole
from src.domains.media.works import WorkRef

_MODES: Final[tuple[Monetization, ...]] = ("flatrate", "free", "ads", "rent", "buy")


def _watch_url(raw: object, ref: WorkRef) -> str | None:
    """Admit only the source's HTTPS watch page for this exact work."""
    if not isinstance(raw, str):
        return None
    try:
        parts = urlsplit(raw)
        valid_origin = (
            parts.scheme == "https"
            and parts.hostname == "www.themoviedb.org"
            and parts.port in (None, 443)
            and parts.username is None
            and parts.password is None
        )
    except ValueError:
        return None
    if (
        not valid_origin
        or parts.fragment
        or parts.path.rstrip("/") != f"/{ref.kind}/{ref.tmdb_id}/watch"
    ):
        return None
    return raw


def _offers(region: Mapping[str, object]) -> tuple[WatchOffer, ...]:
    found: dict[tuple[int, Monetization], WatchOffer] = {}
    for mode in _MODES:
        values = region.get(mode, [])
        if not isinstance(values, list):
            raise TmdbError(REASON_UNREADABLE)
        for value in values:
            if not isinstance(value, dict):
                raise TmdbError(REASON_UNREADABLE)
            identifier = whole(value.get("provider_id"))
            if identifier is None or not 0 < identifier <= MEDIA_TMDB_ID_MAX:
                raise TmdbError(REASON_UNREADABLE)
            found.setdefault(
                (identifier, mode),
                WatchOffer(
                    provider_id=identifier,
                    monetization=mode,
                    provider_name=text(value.get("provider_name"), MEDIA_CINEMA_TEXT_MAX_CHARS),
                    logo_path=image_path(value.get("logo_path")),
                ),
            )
    return tuple(found.values())


def availability_from(
    payload: Mapping[str, object], *, ref: WorkRef, country: str, observed_at: datetime
) -> Availability:
    """Project a successful regional reading, including verified absence.

    Args:
        payload: The exact work's watch/providers response.
        ref: Typed work identity; a conflicting response ID is refused.
        country: Declared Media country, independent of display language.
        observed_at: Start of the successful HTTP attempt, never publication time.

    Returns:
        An immutable regional observation.

    Raises:
        TmdbError: A malformed response cannot prove absence or an offer.
    """
    country = require_country(country).code
    if "id" in payload and whole(payload["id"]) != ref.tmdb_id:
        raise TmdbError(REASON_UNREADABLE)
    regions = payload.get("results")
    if not isinstance(regions, dict):
        raise TmdbError(REASON_UNREADABLE)
    region = regions.get(country, {})
    if not isinstance(region, dict):
        raise TmdbError(REASON_UNREADABLE)
    return Availability(
        ref=ref,
        country=country,
        observed_at=observed_at,
        expires_at=observed_at + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS),
        offers=_offers(region),
        url=_watch_url(region.get("link"), ref),
    )


async def peek_availability(ref: WorkRef, *, country: str) -> Availability | None:
    """Read an already fresh regional offer without causing title-search fan-out."""
    code = require_country(country).code
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:offers:{ref.key}:{code}"
    return await read_observation(
        key,
        Availability,
        now=datetime.now(UTC),
        matches=lambda value: value.ref == ref and value.country == code,
    )


async def read_availability(
    ref: WorkRef, *, country: str, client: TmdbClient | None = None
) -> Availability:
    """Read exact regional offers, renewing only an expired source observation.

    Args:
        ref: Typed work identity.
        country: Validated region.
        client: Optional caller-owned, already authorized job client; never closed here.

    Returns:
        The original fresh observation or a newly successful reading, including empty.

    Raises:
        CinemaUnavailable: The standalone caller's instance connector is disabled.
        TmdbError: Source refusal or malformed response, never converted into empty offers.
    """
    country = require_country(country).code
    if client is None:
        await ensure_tmdb_available()
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:offers:{ref.key}:{country}"

    def matches(value: Availability) -> bool:
        return value.ref == ref and value.country == country

    hit = await peek_availability(ref, country=country)
    if hit is not None:
        return hit
    if client is None:
        async with TmdbClient() as owned:
            observed = await owned.get_observed(f"/{ref.kind}/{ref.tmdb_id}/watch/providers", {})
    else:
        observed = await client.get_observed(f"/{ref.kind}/{ref.tmdb_id}/watch/providers", {})
    value = availability_from(
        observed.payload, ref=ref, country=country, observed_at=observed.observed_at
    )
    if await write_observation(
        key, value, retention_seconds=settings.media_stream_retention_seconds
    ):
        return value
    # A faster concurrent reading may have published while this one awaited its body.
    newer = await read_observation(key, Availability, now=datetime.now(UTC), matches=matches)
    return newer if newer is not None else value

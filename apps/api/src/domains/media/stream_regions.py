"""Provider-declared regional coverage; an unknown reference never means unsupported."""

from datetime import UTC, datetime, timedelta

from pydantic import Field

from src.core.config import settings
from src.core.constants import MEDIA_TMDB_CACHE_PREFIX, MEDIA_TMDB_LIST_TTL_SECONDS
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.stream_models import Observation
from src.domains.media.tmdb_observation_cache import read_observation, write_observation


class StreamRegions(Observation):
    """The complete readable reference, including its original observation instant."""

    countries: tuple[str, ...] = Field(description="ISO country codes declared by TMDB.")


async def read_regions(client: TmdbClient) -> StreamRegions | None:
    """Read through the caller's admission-controlled client, caching only a valid reference."""
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:regions"
    hit = await read_observation(key, StreamRegions, now=datetime.now(UTC))
    if hit is not None:
        return hit
    try:
        observed = await client.get_observed("/watch/providers/regions", {})
    except TmdbError:
        return None
    rows = observed.payload.get("results")
    if not isinstance(rows, list):
        return None
    countries: set[str] = set()
    for row in rows:
        code = row.get("iso_3166_1") if isinstance(row, dict) else None
        if not isinstance(code, str) or len(code) != 2 or not code.isascii() or not code.isalpha():
            return None
        countries.add(code.upper())
    value = StreamRegions(
        countries=tuple(sorted(countries)),
        observed_at=observed.observed_at,
        expires_at=observed.observed_at + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS),
    )
    await write_observation(key, value, retention_seconds=settings.media_stream_retention_seconds)
    return value

"""Cached, bounded discovery cohorts retain the exact source observation deadline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from pydantic import Field

from src.core.config import settings
from src.core.constants import MEDIA_TMDB_CACHE_PREFIX, MEDIA_TMDB_LIST_TTL_SECONDS
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.cinema_service import tmdb_locale
from src.domains.media.stream_models import Observation, StreamWork
from src.domains.media.stream_platforms import STREAM_PLATFORMS, PlatformKey, platform_ids
from src.domains.media.stream_projection import stream_page_from
from src.domains.media.stream_selection import recent_start
from src.domains.media.tmdb_observation_cache import read_observation, write_observation
from src.domains.media.works import WorkKind

type CohortView = Literal["recent", "best", "supplement"]


@dataclass(frozen=True, slots=True)
class Cohort:
    """One fixed first-page reading, never an exhaustive platform catalogue."""

    platform: PlatformKey
    kind: WorkKind
    view: CohortView

    @property
    def key(self) -> str:
        """Provide bounded, nonpersonal source provenance."""
        return f"{self.platform.value}:{self.kind}:{self.view}"


class Discovery(Observation):
    """Selected first-page candidates; unreadable entries remain a partial source."""

    source: str = Field(description="Exact cohort/cache identity.")
    works: tuple[StreamWork, ...] = Field(description="Bounded readable candidates.")
    rejected: int = Field(ge=0, description="Unreadable entries in the source page.")


def offer_filter(platform: PlatformKey, country: str, language: Language) -> dict[str, str | int]:
    """What asks the source for one brand's works in one region: the ONE spelling of it.

    The cohorts of a generation and a platform's own catalogue ask the same question; a
    second spelling of the provider or of its access modes would list different works.

    Args:
        platform: The declared brand.
        country: The declared Media region.
        language: The resolved source language.

    Returns:
        The discovery parameters that name the brand, its region and its admitted modes.
    """
    return {
        "watch_region": country,
        "language": tmdb_locale(language),
        "with_watch_providers": "|".join(str(i) for i in sorted(platform_ids(platform, country))),
        "with_watch_monetization_types": "|".join(sorted(STREAM_PLATFORMS[platform].modes)),
        "include_adult": "false",
    }


def _parameters(
    cohort: Cohort, country: str, language: Language, today: date
) -> dict[str, str | int]:
    params: dict[str, str | int] = {
        **offer_filter(cohort.platform, country, language),
        "page": 1,
        "sort_by": "vote_average.desc" if cohort.view == "best" else "popularity.desc",
    }
    if cohort.view == "best":
        params["vote_count.gte"] = settings.media_stream_min_votes
    if cohort.view == "recent":
        field = "primary_release_date" if cohort.kind == "movie" else "first_air_date"
        params[f"{field}.gte"] = recent_start(
            today, settings.media_stream_recent_months
        ).isoformat()
        params[f"{field}.lte"] = today.isoformat()
    return params


async def read_discovery(
    cohort: Cohort, *, country: str, language: Language, today: date, client: TmdbClient
) -> Discovery | None:
    """Read a cohort or retain a typed failure; a failed page never triggers supplementation."""
    identity = f"{cohort.key}:{country}:{language}:{today}:{settings.media_stream_candidates}:{settings.media_stream_recent_months}:{settings.media_stream_min_votes}"
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:discovery:{identity}"
    hit = await read_observation(
        key, Discovery, now=datetime.now(UTC), matches=lambda item: item.source == identity
    )
    if hit is not None:
        return hit
    try:
        observed = await client.get_observed(
            f"/discover/{cohort.kind}", _parameters(cohort, country, language, today)
        )
        page = stream_page_from(observed.payload, kind=cohort.kind, language=language)
    except TmdbError:
        return None
    value = Discovery(
        source=identity,
        observed_at=observed.observed_at,
        expires_at=observed.observed_at + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS),
        works=page.works[: settings.media_stream_candidates],
        rejected=page.rejected,
    )
    await write_observation(key, value, retention_seconds=settings.media_stream_retention_seconds)
    return value

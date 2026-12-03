"""Build a finite catalogue from discovery candidates and exact regional offers."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from src.core.config import settings
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.countries import require_country
from src.domains.media.stream_discovery import Cohort, CohortView, Discovery, read_discovery
from src.domains.media.stream_models import Availability, Observation, StreamSnapshot, StreamWork
from src.domains.media.stream_offers import read_availability
from src.domains.media.stream_parallel import map_sources
from src.domains.media.stream_platforms import PlatformKey, admitted_platforms
from src.domains.media.stream_regions import StreamRegions, read_regions
from src.domains.media.works import WorkKind, WorkRef


def _supplements(cohorts: list[Cohort], readings: list[Discovery | None]) -> list[Cohort]:
    """Only a pair of successful, completely empty source pages permits one supplement."""
    by_key = {
        (cohort.platform, cohort.kind, cohort.view): value
        for cohort, value in zip(cohorts, readings, strict=True)
    }
    result: list[Cohort] = []
    kinds: tuple[WorkKind, ...] = ("movie", "tv")
    views: tuple[CohortView, ...] = ("recent", "best")
    for platform in PlatformKey:
        for kind in kinds:
            pair = [by_key[platform, kind, view] for view in views]
            if all(item is not None and not item.works and item.rejected == 0 for item in pair):
                result.append(Cohort(platform, kind, "supplement"))
    return result


def _candidates(
    cohorts: list[Cohort], readings: list[Discovery | None]
) -> dict[WorkRef, StreamWork]:
    """Prefer the normal-cohort facts when a supplemental reading repeats an identity."""
    result: dict[WorkRef, StreamWork] = {}
    for cohort, reading in zip(cohorts, readings, strict=True):
        if reading is None:
            continue
        for work in reading.works:
            result.setdefault(
                work.ref, work.model_copy(update={"supplemental": cohort.view == "supplement"})
            )
    return result


async def build_stream_snapshot(
    *, country: str, language: Language, now: datetime, generation: str, client: TmdbClient
) -> StreamSnapshot:
    """Collect through the caller-owned admitted client; no unbounded task fan-out or SQL session.

    Args:
        country: Declared Media region.
        language: Resolved source language.
        now: Aware instant used for the region's discovery calendar.
        generation: Owner epoch/fence identity, validated again at publication.
        client: Authorized client whose every HTTP attempt goes through global admission.

    Returns:
        A complete or explicitly partial immutable generation. Total failure has no dependencies.
    """
    place = require_country(country)
    regions = await read_regions(client)
    if regions is None or place.code not in regions.countries:
        return StreamSnapshot(
            generation=generation,
            country=place.code,
            language=language,
            coverage="unavailable" if regions is None else "unsupported",
            published_at=datetime.now(UTC),
            dependencies=(regions,) if regions is not None else (),
            failed_sources=("coverage",) if regions is None else (),
        )
    today = now.astimezone(ZoneInfo(place.zone)).date()
    kinds: tuple[WorkKind, ...] = ("movie", "tv")
    views: tuple[CohortView, ...] = ("recent", "best")
    cohorts = [
        Cohort(platform, kind, view) for platform in PlatformKey for kind in kinds for view in views
    ]

    async def discover(cohort: Cohort) -> Discovery | None:
        return await read_discovery(
            cohort, country=place.code, language=language, today=today, client=client
        )

    readings = await map_sources(
        cohorts, discover, concurrency=settings.media_stream_http_inflight_max
    )
    supplements = _supplements(cohorts, readings)
    readings.extend(
        await map_sources(
            supplements, discover, concurrency=settings.media_stream_http_inflight_max
        )
    )
    cohorts.extend(supplements)
    candidates = _candidates(cohorts, readings)

    async def offers(work: StreamWork) -> Availability | None:
        try:
            return await read_availability(work.ref, country=place.code, client=client)
        except TmdbError:
            return None

    observed = await map_sources(
        tuple(candidates.values()), offers, concurrency=settings.media_stream_http_inflight_max
    )
    return _snapshot_from(
        country=place.code,
        language=language,
        generation=generation,
        regions=regions,
        cohorts=cohorts,
        readings=readings,
        candidates=candidates,
        observed=observed,
    )


def _successful_dependencies(
    regions: StreamRegions,
    readings: list[Discovery | None],
    observed: list[Availability | None],
) -> list[Observation]:
    """A total discovery or offer outage cannot replace dated content with successful empty."""
    if not any(item is not None for item in readings):
        return []
    if observed and not any(item is not None for item in observed):
        return []
    return [
        regions,
        *[
            Observation(observed_at=item.observed_at, expires_at=item.expires_at)
            for item in readings
            if item is not None
        ],
    ]


def _snapshot_from(
    *,
    country: str,
    language: Language,
    generation: str,
    regions: StreamRegions,
    cohorts: list[Cohort],
    readings: list[Discovery | None],
    candidates: dict[WorkRef, StreamWork],
    observed: list[Availability | None],
) -> StreamSnapshot:
    """Assemble observed facts, keeping negative dependencies and naming every partial source."""
    works: list[StreamWork] = []
    dependencies = _successful_dependencies(regions, readings, observed)
    failures = [
        cohort.key
        for cohort, item in zip(cohorts, readings, strict=True)
        if item is None or item.rejected
    ]
    for work, availability in zip(candidates.values(), observed, strict=True):
        if availability is None:
            failures.append(f"offers:{work.ref.key}")
        elif admitted_platforms(work.ref, availability):
            works.append(work.model_copy(update={"availability": availability}))
        else:
            dependencies.append(availability)
    return StreamSnapshot(
        generation=generation,
        country=country,
        language=language,
        published_at=datetime.now(UTC),
        works=tuple(works),
        dependencies=tuple(dependencies),
        failed_sources=tuple(failures),
    )

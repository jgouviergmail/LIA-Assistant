"""Lazy typed origin reads, sharing Cinema's cache and preserving unknown facts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media.cinema_service import read_film_origins
from src.domains.media.stream_models import StreamWork
from src.domains.media.works import WorkRef


@dataclass(frozen=True, slots=True)
class OriginRead:
    """An immutable typed map, and the exact number of unique unplaceable works."""

    origins: Mapping[WorkRef, tuple[str, ...]]
    unread: int


async def read_stream_origins(works: Sequence[StreamWork], *, client: TmdbClient) -> OriginRead:
    """Read missing movie origins only; a series already carries its own source facts.

    Args:
        works: One bounded generation, optionally narrowed by other filters first.
        client: Authorized job client, with global admission when used by a background job.

    Returns:
        Known countries keyed by kind and ID; unknown includes readable but absent facts.

    """
    unique = {work.ref: work for work in works}
    origins = {ref: work.origin_countries for ref, work in unique.items() if work.origin_countries}
    missing = [
        ref.tmdb_id
        for ref, work in unique.items()
        if ref.kind == "movie" and work.origin_countries is None
    ]
    if missing:
        observed = await read_film_origins(missing, client=client)
        origins.update(
            {
                WorkRef(kind="movie", tmdb_id=identifier): fact.countries
                for identifier, fact in observed.items()
                if fact.countries
            }
        )
    return OriginRead(origins=MappingProxyType(origins), unread=len(unique) - len(origins))

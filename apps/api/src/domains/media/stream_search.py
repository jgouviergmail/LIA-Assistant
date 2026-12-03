"""Explicit title search: one page per kind, bounded exact regional offer verification."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import MEDIA_FILM_SEARCH_MAX_CHARS, MEDIA_STREAM_SEARCH_MAX
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.cinema_service import tmdb_locale
from src.domains.media.ranked_works import alternate
from src.domains.media.stream_models import StreamQuery, StreamWork
from src.domains.media.stream_offers import read_availability
from src.domains.media.stream_projection import StreamPageFacts, stream_page_from
from src.domains.media.works import WorkKind, WorkRef


class StreamSearchResult(BaseModel):
    """Title matches can have no followed offer, or an explicitly unreadable offer source."""

    model_config = ConfigDict(frozen=True)
    works: tuple[StreamWork, ...] = Field(
        description="Bounded title matches with verified offers where readable."
    )
    provider_totals: dict[WorkKind, int | None] = Field(
        description="Provider totals per kind, never an availability total."
    )
    examined: int = Field(
        ge=0, description="Exact number of distinct work identities checked for offers."
    )
    rejected: int = Field(ge=0, description="Unreadable entries in the pages that answered.")
    truncated: bool = Field(description="The pages, display bound or source gaps limit the search.")
    offer_failures: tuple[WorkRef, ...] = Field(
        description="Works whose offer source could not be verified."
    )
    failed_sources: tuple[WorkKind, ...] = Field(
        description="Title endpoints which did not answer readably."
    )


async def _pages(
    client: TmdbClient, text: str, query: StreamQuery
) -> tuple[dict[WorkKind, StreamPageFacts], list[WorkKind]]:
    found: dict[WorkKind, StreamPageFacts] = {}
    failed: list[WorkKind] = []
    kinds: tuple[WorkKind, ...] = (query.kind,) if query.kind else ("movie", "tv")
    for kind in kinds:
        try:
            payload = await client.get(
                f"/search/{kind}",
                {
                    "query": text,
                    "language": tmdb_locale(query.language),
                    "include_adult": "false",
                    "page": 1,
                    **({"region": query.country} if kind == "movie" else {}),
                },
            )
            found[kind] = stream_page_from(payload, kind=kind, language=query.language)
        except TmdbError:
            failed.append(kind)
    return found, failed


async def _search(
    client: TmdbClient, text: str, query: StreamQuery, limit: int
) -> StreamSearchResult:
    pages, failed = await _pages(client, text, query)
    candidates = alternate(
        pages["movie"].works if "movie" in pages else (), pages["tv"].works if "tv" in pages else ()
    )
    selected = candidates[:limit]
    works: list[StreamWork] = []
    offer_failures: list[WorkRef] = []
    for work in selected:
        try:
            observed = await read_availability(work.ref, country=query.country, client=client)
        except TmdbError:
            offer_failures.append(work.ref)
            works.append(work)
        else:
            works.append(work.model_copy(update={"availability": observed}))
    truncated = (
        bool(failed)
        or len(candidates) > limit
        or any(
            page.total is None or page.total > len(page.works) or page.rejected > 0
            for page in pages.values()
        )
    )
    return StreamSearchResult(
        works=tuple(works),
        provider_totals={kind: page.total for kind, page in pages.items()},
        examined=len(selected),
        rejected=sum(page.rejected for page in pages.values()),
        truncated=truncated,
        offer_failures=tuple(offer_failures),
        failed_sources=tuple(failed),
    )


async def search_stream_titles(
    text: str, *, query: StreamQuery, limit: int, client: TmdbClient
) -> StreamSearchResult:
    """Search explicit titles beyond the selection, with no model or covert pagination.

    Args:
        text: Nonempty title within the published text bound.
        query: Country, language and kind of the search. Catalogue ranking filters do not
            narrow a title lookup; each returned work states its actual offers.
        limit: Maximum distinct identities examined, within the published search bound.
        client: Required authorized, admission-controlled job client owned by the caller.

    Returns:
        Matches and separate source totals, cut and failures; no worldwide absence claim.

    Raises:
        ValueError: Invalid title or bound.
    """
    title = text.strip()
    if (
        not title
        or len(title) > MEDIA_FILM_SEARCH_MAX_CHARS
        or not 1 <= limit <= MEDIA_STREAM_SEARCH_MAX
    ):
        raise ValueError("Stream title search is outside its published bounds")
    return await _search(client, title, query, limit)

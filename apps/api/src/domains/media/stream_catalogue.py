"""A chosen platform's own catalogue, read window after window from the source (ADR-401 §23).

A published generation holds a bounded reading of every platform: the selections. A reader
who chooses ONE platform and asks for everything is not asking for a selection: they are
asking for what that platform offers. This reads it as the source lists it for the region,
most popular first, one window per page on screen, and keeps of each window the works whose
regional offers confirm the platform.

Like every Stream reading, a window is read by an admitted background job, never inside a
request: the request stores the window it wants, the job reads it, and the page polls.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis

from src.core.config import settings
from src.core.constants import (
    MEDIA_CINEMA_OFFSET_MAX,
    MEDIA_CINEMA_PAGE_MAX,
    MEDIA_STREAM_CATALOGUE_PAGE_SIZE,
    MEDIA_STREAM_CATALOGUE_PAGES_MAX,
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_LIST_TTL_SECONDS,
)
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.ranked_works import alternate
from src.domains.media.stream_admission import AdmissionAuthority
from src.domains.media.stream_discovery import offer_filter
from src.domains.media.stream_jobs import StreamOwner
from src.domains.media.stream_models import (
    Availability,
    GenreRef,
    Observation,
    StreamQuery,
    StreamWork,
)
from src.domains.media.stream_offers import read_availability
from src.domains.media.stream_parallel import map_sources
from src.domains.media.stream_platforms import PlatformKey, admitted_platforms
from src.domains.media.stream_projection import stream_page_from
from src.domains.media.tmdb_observation_cache import write_observation
from src.domains.media.works import WorkKind

_PREFIX = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:platform"
#: The source lists no further than this many works of one kind.
_KIND_MAX = MEDIA_STREAM_CATALOGUE_PAGE_SIZE * MEDIA_STREAM_CATALOGUE_PAGES_MAX


class PlatformWindow(BaseModel):
    """One page of one platform's catalogue as a reader asked for it: public, never personal."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    country: str = Field(description="Declared Media region.")
    language: Language = Field(description="Resolved source language.")
    platform: PlatformKey = Field(description="The brand whose catalogue is read.")
    kind: WorkKind | None = Field(default=None, description="One type, or both when omitted.")
    genres: tuple[GenreRef, ...] = Field(default=(), description="Typed genres, matched by union.")
    offset: int = Field(ge=0, le=MEDIA_CINEMA_OFFSET_MAX, description="Offset in the catalogue.")
    limit: int = Field(ge=1, le=MEDIA_CINEMA_PAGE_MAX, description="Works asked for.")

    @property
    def digest(self) -> str:
        """Name the window in keys and jobs without spelling its filters there."""
        return sha256(self.model_dump_json().encode()).hexdigest()

    @property
    def kinds(self) -> tuple[WorkKind, ...]:
        """The types read: those asked for that the named genres, if any, can belong to."""
        named = {genre.kind for genre in self.genres}
        asked: tuple[WorkKind, ...] = ("movie", "tv") if self.kind is None else (self.kind,)
        return tuple(kind for kind in asked if not named or kind in named)


class PlatformCatalogue(Observation):
    """What one window held, with the source's own total: an observation like any other."""

    source: str = Field(description="The window's digest.")
    works: tuple[StreamWork, ...] = Field(description="Works whose offers confirm the platform.")
    total: int = Field(
        ge=0, description="Works of this platform and filters a reader can page through."
    )
    cut: bool = Field(
        default=False,
        description="The source lists more than it serves, or than a page can reach: a stated cut.",
    )
    set_aside: int = Field(
        default=0, ge=0, description="Listed works whose offers did not confirm the platform."
    )
    failed_sources: tuple[str, ...] = Field(
        default=(), description="Pages or offers that could not be read."
    )


def window_of(query: StreamQuery, *, offset: int, limit: int) -> PlatformWindow | None:
    """The catalogue window a query asks for, or None when it asks for a selection.

    Args:
        query: The reader's explicit filters.
        offset: Offset within the listing.
        limit: Works per page.

    Returns:
        The window when one platform is chosen under « all » with no origin filter (the
        source cannot filter an origin: that question stays the selection's).
    """
    if query.view != "all" or query.platform is None or query.origin is not None:
        return None
    # One identity whatever the order the genres were named in.
    genres = {(genre.kind, genre.tmdb_id): genre for genre in query.genres}
    window = PlatformWindow(
        country=query.country,
        language=query.language,
        platform=query.platform,
        kind=query.kind,
        genres=tuple(genres[key] for key in sorted(genres)),
        offset=offset,
        limit=limit,
    )
    # A type whose every named genre belongs to the other type matches nothing: the selection
    # answers that with an empty list, where the source, asked without a genre, would list all.
    return window if window.kinds else None


def catalogue_key(window: PlatformWindow) -> str:
    """Where a window's observation is kept."""
    return f"{_PREFIX}:{window.digest}"


#: What a platform's page answers where a selection names its generation. A listing is the
#: source's current one: its pages are observations with their own deadlines, never frozen
#: together, so nothing here expires a reader's place in it.
CATALOGUE_GENERATION = "platform"


def next_window(window: PlatformWindow, total: int) -> PlatformWindow | None:
    """The window a reader of this one turns to, while the listing goes on.

    Args:
        window: The window being read.
        total: The works the listing holds.

    Returns:
        The following window, or None at the listing's end.
    """
    offset = window.offset + window.limit
    if offset >= total or offset > MEDIA_CINEMA_OFFSET_MAX:
        return None
    return window.model_copy(update={"offset": offset})


def _taken(upto: int, own: int, other: int, *, leads: bool) -> int:
    """How many of a list's works stand among the first ``upto`` merged positions."""
    paired = min(own, other)
    in_pairs = min(upto, 2 * paired)
    count = (in_pairs + (1 if leads else 0)) // 2
    if own > other:
        count += max(0, upto - 2 * paired)
    return min(count, own)


def split_window(
    offset: int, limit: int, first: int, second: int
) -> tuple[tuple[int, int], tuple[int, int]]:
    """Where a window of two alternated lists falls in each of them.

    The two lists are merged as `alternate` merges them: one of the first, one of the
    second, then the longer alone once the shorter ends.

    Args:
        offset: The window's first merged position.
        limit: The window's length.
        first: The first list's length.
        second: The second list's length.

    Returns:
        ``(start, count)`` in the first list, then in the second.
    """
    end = min(offset + limit, first + second)
    start = min(offset, end)
    first_start = _taken(start, first, second, leads=True)
    second_start = _taken(start, second, first, leads=False)
    return (
        (first_start, _taken(end, first, second, leads=True) - first_start),
        (second_start, _taken(end, second, first, leads=False) - second_start),
    )


async def remember_window(redis: Redis, window: PlatformWindow) -> None:
    """Keep what a job is asked to read: the job's key carries only the window's digest."""
    await redis.set(
        f"{catalogue_key(window)}:window",
        window.model_dump_json(),
        ex=settings.media_stream_retention_seconds,
    )


async def recall_window(redis: Redis, digest: str) -> PlatformWindow | None:
    """The window a digest names, while it is kept: never one that names another.

    Args:
        redis: The Stream authority's connection.
        digest: What a job, or an explicit gesture, names.

    Returns:
        The kept window, or None when nothing readable is kept under that name.
    """
    raw = await redis.get(f"{_PREFIX}:{digest}:window")
    if not isinstance(raw, str):
        return None
    try:
        window = PlatformWindow.model_validate_json(raw)
    except ValueError:
        return None
    return window if window.digest == digest else None


class _Listing(BaseModel):
    """One kind's part of a window, and what the source says of the whole kind."""

    model_config = ConfigDict(frozen=True)
    works: tuple[StreamWork, ...] = Field(default=(), description="The works of the slice.")
    total: int = Field(default=0, ge=0, description="The kind's works the source serves.")
    cut: bool = Field(default=False, description="The source lists more of the kind than that.")
    observed_at: datetime | None = Field(default=None, description="Earliest page read.")
    failed: bool = Field(default=False, description="A page of the slice could not be read.")


type _SourcePage = tuple[tuple[StreamWork, ...], int, datetime]


class _Source:
    """One window's readings of the source: a page two steps need is read once."""

    def __init__(self, client: TmdbClient, window: PlatformWindow) -> None:
        self._client = client
        self._window = window
        self._read: dict[tuple[WorkKind, int], _SourcePage] = {}

    async def page(self, kind: WorkKind, number: int) -> _SourcePage:
        """One page of one kind's listing: its works, the kind's listed total, its instant."""
        held = self._read.get((kind, number))
        if held is not None:
            return held
        window = self._window
        params: dict[str, str | int] = {
            **offer_filter(window.platform, window.country, window.language),
            "page": number,
            "sort_by": "popularity.desc",
        }
        genres = sorted(genre.tmdb_id for genre in window.genres if genre.kind == kind)
        if genres:
            params["with_genres"] = "|".join(str(genre) for genre in genres)
        observed = await self._client.get_observed(f"/discover/{kind}", params)
        facts = stream_page_from(observed.payload, kind=kind, language=window.language)
        listed = facts.total if facts.total is not None else len(facts.works)
        read = (facts.works, listed, observed.observed_at)
        self._read[(kind, number)] = read
        return read


async def _slice(source: _Source, kind: WorkKind, start: int, count: int) -> _Listing:
    """Read the pages a slice of one kind stands on; the first page read says the total."""
    size = MEDIA_STREAM_CATALOGUE_PAGE_SIZE
    numbers = range(start // size + 1, (start + max(count, 1) - 1) // size + 2)
    works: list[StreamWork] = []
    listed, observed, failed = 0, None, False
    for number in numbers:
        if number > MEDIA_STREAM_CATALOGUE_PAGES_MAX:
            break
        try:
            page, listed, at = await source.page(kind, number)
        except TmdbError:
            failed = True
            break
        observed = at if observed is None else min(observed, at)
        works.extend(page)
    first = (numbers.start - 1) * size
    return _Listing(
        works=tuple(works[start - first : start - first + count]),
        total=min(listed, _KIND_MAX),
        cut=listed > _KIND_MAX,
        observed_at=observed,
        failed=failed,
    )


def _spans(
    window: PlatformWindow, heads: dict[WorkKind, _Listing]
) -> dict[WorkKind, tuple[int, int]]:
    """Where the window falls in each kind read, from the totals their first pages said."""
    kinds = window.kinds
    if len(kinds) == 1:
        return {kinds[0]: (window.offset, window.limit)}
    first, second = kinds
    return dict(
        zip(
            kinds,
            split_window(window.offset, window.limit, heads[first].total, heads[second].total),
            strict=True,
        )
    )


def _merged(window: PlatformWindow, parts: dict[WorkKind, _Listing]) -> list[StreamWork]:
    """The window's works in the listing's order: alternated when both kinds are read."""
    kinds = window.kinds
    if len(kinds) == 1:
        return list(parts[kinds[0]].works)
    return alternate(parts[kinds[0]].works, parts[kinds[1]].works)


class _Confirmation(BaseModel):
    """What the regional offers said of a window's listed works."""

    model_config = ConfigDict(frozen=True)
    kept: tuple[StreamWork, ...] = Field(description="Works whose offers confirm the platform.")
    unread: tuple[str, ...] = Field(description="Works whose offers could not be read.")
    deadline: datetime | None = Field(
        description="Earliest deadline of the offers read, a refusal's included."
    )


async def _confirmed(
    window: PlatformWindow, listed: list[StreamWork], client: TmdbClient
) -> _Confirmation:
    """Keep the listed works whose regional offers confirm the platform; name the unread."""

    async def offers(work: StreamWork) -> Availability | None:
        try:
            return await read_availability(work.ref, country=window.country, client=client)
        except TmdbError:
            return None

    observed = await map_sources(
        tuple(listed), offers, concurrency=settings.media_stream_http_inflight_max
    )
    kept: list[StreamWork] = []
    unread: list[str] = []
    for work, availability in zip(listed, observed, strict=True):
        if availability is None:
            unread.append(f"offers:{work.ref.key}")
        elif any(
            offer.platform == window.platform
            for offer in admitted_platforms(work.ref, availability)
        ):
            kept.append(work.model_copy(update={"availability": availability}))
    return _Confirmation(
        kept=tuple(kept),
        unread=tuple(unread),
        # « Not on this platform » is an observation too: it dates the page as an offer does.
        deadline=min((item.expires_at for item in observed if item is not None), default=None),
    )


async def read_platform_window(window: PlatformWindow, *, client: TmdbClient) -> PlatformCatalogue:
    """Read one window of a platform's catalogue and confirm each work's regional offer.

    Args:
        window: The page asked for.
        client: An admitted client: every attempt goes through the global admission.

    Returns:
        The works of the window whose offers confirm the platform, the source's total for
        the platform and its filters, and what could not be read or confirmed.

    Raises:
        TmdbError: No page of the window could be read at all.
    """
    kinds = window.kinds
    source = _Source(client, window)
    # The totals decide where the window falls in each kind: the first page of each says them.
    heads = {kind: await _slice(source, kind, 0, 0) for kind in kinds}
    if all(head.failed for head in heads.values()):
        raise TmdbError("unavailable")
    spans = _spans(window, heads)
    parts = {
        kind: await _slice(source, kind, *spans[kind]) if spans[kind][1] else _Listing()
        for kind in kinds
    }
    listed = _merged(window, parts)
    offers = await _confirmed(window, listed, client)
    return _observation(window, heads, parts, listed=len(listed), offers=offers)


def _observation(
    window: PlatformWindow,
    heads: dict[WorkKind, _Listing],
    parts: dict[WorkKind, _Listing],
    *,
    listed: int,
    offers: _Confirmation,
) -> PlatformCatalogue:
    """State what a window's readings hold: its date, its total, its cut and what failed.

    Args:
        window: The page asked for.
        heads: Each kind's first page, which says the kind's total.
        parts: Each kind's slice of the window.
        listed: Works the source listed in the window.
        offers: What the regional offers said of them.

    Returns:
        The window's observation, dated at its earliest reading and due at its earliest
        dependency: the listing, or an offer read before it.
    """
    readings = (*heads.values(), *parts.values())
    at = min(item.observed_at for item in readings if item.observed_at)
    deadline = at + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS)
    served = sum(head.total for head in heads.values())
    # A page reaches no further than the published offset bound: the total never promises more.
    total = min(served, MEDIA_CINEMA_OFFSET_MAX)
    unreadable = tuple(
        f"{window.platform.value}:{kind}"
        for kind in window.kinds
        if heads[kind].failed or parts[kind].failed
    )
    return PlatformCatalogue(
        source=window.digest,
        observed_at=at,
        expires_at=min(deadline, offers.deadline or deadline),
        works=offers.kept,
        total=total,
        cut=total < served or any(head.cut for head in heads.values()),
        set_aside=listed - len(offers.kept) - len(offers.unread),
        failed_sources=(*unreadable, *offers.unread),
    )


async def execute_platform_window(
    authority: AdmissionAuthority, owner: StreamOwner, client: TmdbClient
) -> bool:
    """Read the window a job was queued for, and keep its observation.

    Args:
        authority: The global Stream authority.
        owner: The job's current owner; its source is the window's digest.
        client: The owner's admitted client.

    Returns:
        Whether the window was read: False when it is no longer asked for, or names another.
    """
    window = await recall_window(authority.redis, owner.job.source)
    if (
        window is None
        or window.country != owner.job.country
        or window.language != owner.job.language
    ):
        return False
    catalogue = await read_platform_window(window, client=client)
    await write_observation(
        catalogue_key(window), catalogue, retention_seconds=settings.media_stream_retention_seconds
    )
    return True

"""Fast Stream reads over immutable caches; source work belongs to the registered drain."""

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from redis.exceptions import RedisError

from src.core.constants import (
    MEDIA_CINEMA_OFFSET_MAX,
    MEDIA_CINEMA_PAGE_MAX,
    MEDIA_STREAM_POLL_RETRY_SECONDS,
)
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_admission import AdmissionLost
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.stream_access import ensure_stream_available
from src.domains.media.stream_admission import AdmissionAuthority, stream_authority
from src.domains.media.stream_cache import OriginSnapshot, read_origins, read_snapshot
from src.domains.media.stream_catalogue import (
    CATALOGUE_GENERATION,
    PlatformCatalogue,
    PlatformWindow,
    catalogue_key,
    next_window,
    recall_window,
    remember_window,
    window_of,
)
from src.domains.media.stream_jobs import BuildState, StreamJobKey
from src.domains.media.stream_models import StreamQuery, StreamSnapshot
from src.domains.media.stream_reads import StreamPage, StreamRead, catalogue_page, stream_page
from src.domains.media.stream_runner import kick_drain
from src.domains.media.stream_title_jobs import TitleSearchRead, request_title_search
from src.domains.media.tmdb_observation_cache import read_observation


def _pending(state: BuildState, now: datetime, page: StreamPage | None = None) -> StreamRead:
    active = state.status in ("queued", "running")
    return StreamRead(
        status="preparing" if active else "deferred",
        reason=state.reason or (None if active else "result_expired"),
        page=page,
        server_now=now,
        retry_after_seconds=MEDIA_STREAM_POLL_RETRY_SECONDS if active else None,
    )


async def _schedule(
    authority: AdmissionAuthority,
    job: StreamJobKey,
    now: datetime,
    page: StreamPage | None = None,
    *,
    refresh_completed: bool = False,
) -> StreamRead:
    """An admission outage cannot withdraw dated facts already read for this request."""
    try:
        state = await authority.enqueue(job, refresh_completed=refresh_completed)
    except AdmissionLost:
        return StreamRead(
            status="deferred", reason="authority_unavailable", page=page, server_now=now
        )
    kick_drain()
    return _pending(state, now, page)


async def _origin_read(
    authority: AdmissionAuthority,
    snapshot: StreamSnapshot,
    query: StreamQuery,
    *,
    revision: str | None,
    now: datetime,
) -> OriginSnapshot | StreamRead | None:
    if query.origin is None or not any(
        work.ref.kind == "movie" and work.origin_countries is None for work in snapshot.works
    ):
        return None
    origins = await read_origins(authority.redis, snapshot, revision=revision)
    if origins is not None:
        return origins
    if revision is not None:
        return StreamRead(status="unavailable", reason="origin_revision_expired", server_now=now)
    job = StreamJobKey(
        kind="origins", country=query.country, language=query.language, source=snapshot.generation
    )
    state = await authority.enqueue(job)
    kick_drain()
    return _pending(state, now).model_copy(update={"origin_generation": snapshot.generation})


async def _platform_read(
    authority: AdmissionAuthority, window: PlatformWindow, *, generation: str | None, now: datetime
) -> StreamRead:
    """Serve one window of a platform's own catalogue, or say that it is being read.

    The window is an observation like a generation's cohorts: fresh, it is the page; stale
    or absent, a job reads it again and the dated page, if any, stays on screen meanwhile.
    """
    if generation not in (None, CATALOGUE_GENERATION):
        # A place kept in a selection is no place in a platform's listing.
        return StreamRead(status="unavailable", reason="generation_expired", server_now=now)
    found = await read_observation(
        catalogue_key(window),
        PlatformCatalogue,
        now=now,
        allow_stale=True,
        matches=lambda item: item.source == window.digest,
    )
    # Kept for as long as the window is read: a job, or an explicit gesture, names it.
    await remember_window(authority.redis, window)
    job = StreamJobKey(
        kind="platform", country=window.country, language=window.language, source=window.digest
    )
    page = catalogue_page(found, window, now=now) if found is not None else None
    if found is not None and page is not None and found.is_fresh(now):
        read = await _fresh_read(authority, job, page, now, since=found.observed_at)
        # A read-ahead is a courtesy: nothing it meets ever fails the page on screen.
        with suppress(AdmissionLost, RedisError):
            await _read_ahead(authority, window, total=found.total, now=now)
    else:
        # A reading that ended and whose observation is gone or stale is read again.
        read = await _schedule(authority, job, now, page, refresh_completed=True)
    return read.model_copy(update={"platform_window": window.digest})


async def _read_ahead(
    authority: AdmissionAuthority, window: PlatformWindow, *, total: int, now: datetime
) -> None:
    """Have the page after the one being read prepared: a turn then finds it there.

    One window ahead of a reader, never a chain: only a page someone is reading asks for its
    next. A first reading waits for a job (the source's pages, then each work's offers at the
    instance's pace); read ahead, the following page is already an observation when the reader
    turns to it.
    """
    following = next_window(window, total)
    if following is None:
        return
    held = await read_observation(
        catalogue_key(following),
        PlatformCatalogue,
        now=now,
        matches=lambda item: item.source == following.digest,
    )
    if held is not None:
        return
    await remember_window(authority.redis, following)
    job = StreamJobKey(
        kind="platform",
        country=following.country,
        language=following.language,
        source=following.digest,
    )
    await authority.enqueue(job, refresh_completed=True)
    kick_drain()


async def _read(
    authority: AdmissionAuthority,
    query: StreamQuery,
    *,
    generation: str | None,
    origin_revision: str | None,
    offset: int,
    limit: int,
    now: datetime,
) -> StreamRead:
    snapshot = await read_snapshot(
        authority.redis, country=query.country, language=query.language, generation=generation
    )
    if snapshot is None and generation is not None:
        return StreamRead(status="unavailable", reason="generation_expired", server_now=now)
    job = StreamJobKey(kind="catalogue", country=query.country, language=query.language)
    if snapshot is None:
        return await _schedule(authority, job, now)
    if snapshot.coverage == "unsupported":
        if snapshot.is_fresh(now):
            return StreamRead(status="unavailable", reason="country_unsupported", server_now=now)
        return await _schedule(authority, job, now, refresh_completed=True)
    origins = await _origin_read(authority, snapshot, query, revision=origin_revision, now=now)
    if isinstance(origins, StreamRead):
        return origins
    if offset and origins is not None and origin_revision is None:
        raise ValueError("A later origin page requires its original origin revision")
    page = stream_page(snapshot, query, origins=origins, now=now, offset=offset, limit=limit)
    if snapshot.is_fresh(now):
        if generation is None:
            return await _fresh_read(authority, job, page, now, since=snapshot.published_at)
        return StreamRead(status="ready", page=page, server_now=now)
    return await _schedule(authority, job, now, page, refresh_completed=True)


async def _fresh_read(
    authority: AdmissionAuthority,
    job: StreamJobKey,
    page: StreamPage,
    now: datetime,
    *,
    since: datetime,
) -> StreamRead:
    """Keep fresh facts while an explicit refresh is pending or has since failed.

    Args:
        authority: The global Stream authority.
        job: The work that reads these facts again.
        page: The fresh page on hand.
        now: The read's instant.
        since: When the facts on hand were read: only a later verdict speaks of a newer try.
    """
    try:
        state = await authority.state(job)
    except AdmissionLost:
        return StreamRead(
            status="deferred", reason="authority_unavailable", page=page, server_now=now
        )
    if state is not None and (
        state.status in ("queued", "running")
        or (state.status != "succeeded" and state.updated > since.timestamp())
    ):
        return _pending(state, now, page)
    return StreamRead(status="ready", page=page, server_now=now)


async def read_stream(
    query: StreamQuery,
    *,
    generation: str | None,
    offset: int,
    limit: int,
    origin_revision: str | None = None,
    bounded: bool = False,
) -> StreamRead:
    """Return immediately available facts/state; never await a cold source build.

    Args:
        query: Explicit regional, language and view filters.
        generation: Pin every subsequent page to the first response's generation.
        offset: Offset within the entire filtered selection.
        limit: Bounded page size, shared with Media's catalogue contract.
        origin_revision: Pin the origin evidence used on an earlier page.
        bounded: Answer from the published selection even where one platform's own listing
            would: for a caller that cannot wait for a page's job, such as an assistant tool,
            whose answer then says it is a selection.

    Returns:
        Honest preparation/failure state, optionally alongside dated facts.

    Raises:
        ValueError: Pagination outside the published bounds or an unpinned later page.
    """
    if (
        not 0 <= offset <= MEDIA_CINEMA_OFFSET_MAX
        or not 1 <= limit <= MEDIA_CINEMA_PAGE_MAX
        or (offset and generation is None)
    ):
        raise ValueError("Invalid Stream pagination")
    now = datetime.now(UTC)
    try:
        await ensure_stream_available()
        authority = await stream_authority()
        window = None if bounded else window_of(query, offset=offset, limit=limit)
        if window is not None:
            return await _platform_read(authority, window, generation=generation, now=now)
        return await _read(
            authority,
            query,
            generation=generation,
            origin_revision=origin_revision,
            offset=offset,
            limit=limit,
            now=now,
        )
    except CinemaUnavailable as error:
        return StreamRead(status="unavailable", reason=error.reason, server_now=now)
    except AdmissionLost, RedisError:
        return StreamRead(status="deferred", reason="authority_unavailable", server_now=now)


async def _refresh_job(
    authority: AdmissionAuthority,
    *,
    country: str,
    language: Language,
    generation: str | None,
    window: str | None,
) -> StreamJobKey:
    """Name what an explicit gesture reads again, once what it names is known to be kept."""
    if window is not None:
        kept = await recall_window(authority.redis, window)
        if kept is None or kept.country != country or kept.language != language:
            raise ValueError("A platform refresh requires a kept window")
        return StreamJobKey(kind="platform", country=country, language=language, source=window)
    if generation is not None:
        snapshot = await read_snapshot(
            authority.redis, country=country, language=language, generation=generation
        )
        if snapshot is None:
            raise ValueError("Origin refresh requires a retained generation")
    return StreamJobKey(
        kind="catalogue" if generation is None else "origins",
        country=country,
        language=language,
        source=generation or "",
    )


async def request_stream_refresh(
    *,
    country: str,
    language: Language,
    generation: str | None = None,
    window: str | None = None,
) -> BuildState:
    """An explicit gesture may rearm a failed job, subject to the same global authority.

    Args:
        country: The reader's validated region.
        language: The reader's resolved language.
        generation: A retained generation whose origin evidence is read again.
        window: A platform catalogue window read again, as its page named it.

    Returns:
        The admitted attempt's state.

    Raises:
        ValueError: The generation or the window named is no longer kept.
    """
    await ensure_stream_available()
    authority = await stream_authority()
    job = await _refresh_job(
        authority, country=country, language=language, generation=generation, window=window
    )
    state = await authority.enqueue(job, explicit=True)
    kick_drain()
    return state


async def read_title_search(
    user_id: UUID, request_id: UUID, *, text: str, query: StreamQuery, limit: int
) -> TitleSearchRead:
    """An explicit title search and its polling join the same admitted owner-scoped job."""
    result = await request_title_search(user_id, request_id, text=text, query=query, limit=limit)
    kick_drain()
    return result


#: A region's catalogue as a reader outside the Stream page may know it.
CatalogueState = Literal["ready", "preparing", "deferred", "unavailable"]


async def prepare_catalogue(*, country: str, language: Language) -> CatalogueState:
    """Ask for a region's catalogue as the Stream page's first read does, reading no page of it.

    For a reader of the catalogue outside its page (the feed's update, owner 2026-12-14: the
    first of the two pages visited prepares it): an absent or stale catalogue is scheduled on
    the registered drain, a fresh one is left as it is. Never awaits the build.

    Args:
        country: The region.
        language: The catalogue's language.

    Returns:
        ``ready`` (fresh), ``preparing`` (queued or running), ``deferred`` (the admission could
        not take it now) or ``unavailable`` (Stream is not served).
    """
    now = datetime.now(UTC)
    try:
        await ensure_stream_available()
        authority = await stream_authority()
        snapshot = await read_snapshot(authority.redis, country=country, language=language)
        if snapshot is not None and snapshot.is_fresh(now):
            return "ready"
        job = StreamJobKey(kind="catalogue", country=country, language=language)
        read = await _schedule(authority, job, now, refresh_completed=snapshot is not None)
    except CinemaUnavailable:
        return "unavailable"
    except AdmissionLost, RedisError:
        return "deferred"
    return "preparing" if read.status == "preparing" else "deferred"


async def catalogue_preparing(*, country: str, language: Language) -> bool:
    """Whether a region's catalogue build is queued or running now; never schedules one.

    What « being prepared » may say of a catalogue still absent: a build actually under way.

    Args:
        country: The region.
        language: The catalogue's language.

    Returns:
        ``True`` while its build is queued or running.
    """
    try:
        authority = await stream_authority()
        state = await authority.state(
            StreamJobKey(kind="catalogue", country=country, language=language)
        )
    except AdmissionLost, RedisError:
        return False
    return state is not None and state.status in ("queued", "running")


async def peek_stream_snapshot(*, country: str, language: Language) -> StreamSnapshot | None:
    """Read fresh cached catalogue facts for home/Ce soir without ever warming a source."""
    try:
        await ensure_stream_available()
        authority = await stream_authority()
        snapshot = await read_snapshot(authority.redis, country=country, language=language)
    except CinemaUnavailable, AdmissionLost, RedisError:
        return None
    return snapshot if snapshot is not None and snapshot.is_fresh(datetime.now(UTC)) else None

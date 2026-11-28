"""The matching pass: the films of the guides people read, matched to TMDB films.

It runs at each sweep tick on the scheduler leader, after the refreshes
(``tv_ingestion.run_media_tv_sweep``), so a new generation's films are matched within
one tick of its switch and a pass cut short resumes at the next one:

- **bounded**: ``MEDIA_TV_MATCH_BATCH_MAX`` titles per tick, the soonest airing first
  across every guide read lately (one queue, a key decided once per language);
- **the instance's connector first** (ADR-307): TMDB off or keyless without its key,
  nothing is searched and the tick says so (``skipped``);
- **no session across a request** (ADR-304): the titles are read on one short session,
  the decisions written by ``MEDIA_TV_MATCH_WRITE_BATCH`` on short sessions of their own;
- **a failure is never a decision** (ADR-303): a TMDB failure stops the pass
  (``failed``); what was decided is kept and the rest waits for the next tick — filing
  it « no match » would hide the film for a week.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta

import structlog

from src.core.constants import (
    MEDIA_TV_MATCH_BATCH_MAX,
    MEDIA_TV_MATCH_FRESH_SECONDS,
    MEDIA_TV_MATCH_SEARCH_PAGES_MAX,
    MEDIA_TV_MATCH_WRITE_BATCH,
    MEDIA_TV_REQUESTED_WINDOW_DAYS,
)
from src.domains.connectors.clients.tmdb_client import REASON_NOT_FOUND, TmdbClient, TmdbError
from src.domains.media.cinema import Film, films_from, runtime_minutes, total_pages
from src.domains.media.cinema_service import tmdb_locale, tmdb_unavailable_reason
from src.domains.media.title_match_repository import (
    PendingTitle,
    TitleDecision,
    pending_titles,
    read_generations,
    save_decisions,
)
from src.domains.media.title_matching import candidates, decide, needs_runtimes, title_identity
from src.domains.media.tv_sources import TvSource, tv_source
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_media import media_tv_title_matches_total

logger = structlog.get_logger(__name__)

Queued = tuple[TvSource, PendingTitle]


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def run_title_matching(
    *, clock: Callable[[], datetime] = _utcnow, budget: int = MEDIA_TV_MATCH_BATCH_MAX
) -> int:
    """One tick's matching: the soonest pending films of every guide read lately.

    Args:
        clock: The present.
        budget: How many titles this tick may decide.

    Returns:
        How many titles were decided (matched or not).
    """
    if await tmdb_unavailable_reason() is not None:
        media_tv_title_matches_total.labels(outcome="skipped").inc()
        return 0
    now = clock()
    return await _match(await _queue(now, budget), now=now)


async def _queue(now: datetime, budget: int) -> list[Queued]:
    """Every guide's pending films in one queue, the soonest first, a key once per language."""
    queued: list[Queued] = []
    async with get_db_context() as db:
        generations = await read_generations(
            db, now=now, requested_within=timedelta(days=MEDIA_TV_REQUESTED_WINDOW_DAYS)
        )
        for key, generation_id in generations:
            source = tv_source(key)
            if source is None:
                continue
            pending = await pending_titles(
                db,
                generation_id,
                language=source.language,
                now=now,
                fresh_after=now - timedelta(seconds=MEDIA_TV_MATCH_FRESH_SECONDS),
                limit=budget,
            )
            queued.extend((source, title) for title in pending)
    queued.sort(key=lambda item: (item[1].start_at, item[0].country, item[1].match_key))
    seen: set[tuple[str, str]] = set()
    soonest: list[Queued] = []
    for source, title in queued:
        if (source.language, title.match_key) not in seen:
            seen.add((source.language, title.match_key))
            soonest.append((source, title))
    return soonest[: max(budget, 0)]


async def _match(queue: Sequence[Queued], *, now: datetime) -> int:
    """Decide the queue in its order; how many decisions were filed."""
    if not queue:
        return 0
    batches: dict[str, list[TitleDecision]] = {}
    filed = 0
    country: str | None = None
    try:
        async with TmdbClient() as tmdb:
            for source, title in queue:
                country = source.country
                batch = batches.setdefault(source.language, [])
                batch.append(await _decide(tmdb, title, tmdb_locale(source.language)))
                if len(batch) >= MEDIA_TV_MATCH_WRITE_BATCH:
                    filed += await _file(source.language, batch, now)
                    batch.clear()
    except TmdbError as error:
        media_tv_title_matches_total.labels(outcome="failed").inc()
        logger.warning("media_tv_matching_stopped", country=country, reason=error.reason)
    for language, batch in batches.items():
        filed += await _file(language, batch, now)
    return filed


async def _search(tmdb: TmdbClient, title: str, locale: str) -> tuple[list[Film], bool]:
    """The search's results over its first pages, and whether those were all of them."""
    params: dict[str, str | int] = {"query": title, "language": locale, "include_adult": "false"}
    first = await tmdb.get("/search/movie", {**params, "page": 1})
    listed = total_pages(first)
    films = films_from(first)
    for page in range(2, min(listed, MEDIA_TV_MATCH_SEARCH_PAGES_MAX) + 1):
        films.extend(films_from(await tmdb.get("/search/movie", {**params, "page": page})))
    return films, listed <= MEDIA_TV_MATCH_SEARCH_PAGES_MAX


async def _decide(tmdb: TmdbClient, title: PendingTitle, locale: str) -> TitleDecision:
    films, complete = await _search(tmdb, title.title, locale)
    found = candidates(films, title_identity(title.title), title.year)
    runtimes = (
        {film.tmdb_id: await _runtime(tmdb, film.tmdb_id, locale) for film in found}
        if needs_runtimes(found, title.year, complete=complete)
        else {}
    )
    film = decide(
        found,
        year=title.year,
        slot_minutes=title.slot_minutes,
        runtimes=runtimes,
        complete=complete,
    )
    return TitleDecision(match_key=title.match_key, film=film)


async def _runtime(tmdb: TmdbClient, tmdb_id: int, locale: str) -> int | None:
    try:
        payload = await tmdb.get(f"/movie/{tmdb_id}", {"language": locale})
    except TmdbError as error:
        if error.reason == REASON_NOT_FOUND:
            return None
        raise
    return runtime_minutes(payload.get("runtime"))


async def _file(language: str, batch: Sequence[TitleDecision], now: datetime) -> int:
    if not batch:
        return 0
    async with get_db_context() as db:
        await save_decisions(db, language, batch, now=now)
    for decision in batch:
        outcome = "matched" if decision.film is not None else "unmatched"
        media_tv_title_matches_total.labels(outcome=outcome).inc()
    return len(batch)

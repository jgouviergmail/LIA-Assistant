"""One deterministic, cache-only Stream selection for home and Tonight.

Preferences narrow the existing views. A kept work wins within that ordering;
other suggestions need the catalogue's own vote threshold. A preference is
never evidence that the person subscribes to a provider.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from time import monotonic
from typing import Literal

import structlog
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from redis.exceptions import RedisError

from src.core.i18n_types import Language
from src.domains.media.stream_api import work_response
from src.domains.media.stream_cache import read_snapshot
from src.domains.media.stream_models import (
    GenreRef,
    StreamQuery,
    StreamSnapshot,
    StreamView,
    StreamWork,
)
from src.domains.media.stream_platforms import admitted_platforms
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.stream_schemas import StreamWorkResponse
from src.domains.media.stream_selection import has_credible_rating, select_stream
from src.domains.media.works import WorkKind, WorkRef
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

type StreamTonightState = Literal["used", "empty", "not_prepared", "stale", "unavailable"]


class StreamTonightPick(BaseModel):
    """One typed work, with deterministic provenance and an optional AI reason."""

    model_config = ConfigDict(frozen=True)
    work: StreamWorkResponse = Field(description="The observed regional work and offers.")
    source: Literal["kept", "selection"] = Field(description="Why this work was prioritized.")
    reason: str | None = Field(default=None, description="Optional reason from the curator.")


class StreamTonight(BaseModel):
    """A dated observation, never a promise of present access or a subscription."""

    model_config = ConfigDict(frozen=True)
    state: StreamTonightState = Field(
        default="not_prepared", description="Why the source offers these picks or none."
    )
    picks: tuple[StreamTonightPick, ...] = Field(default=(), description="At most one per kind.")
    complete: bool = Field(default=False, description="Every discovery source answered.")
    fresh_until: AwareDatetime | None = Field(
        default=None, description="Earliest dependency expiry; never renewed by this read."
    )

    def at(self, now: datetime) -> StreamTonight:
        """Retained home data may keep its record, never expired suggestions."""
        if self.state not in ("used", "empty"):
            return self
        if self.fresh_until is not None and now < self.fresh_until:
            return self
        return self.model_copy(update={"state": "stale", "picks": ()})


def stream_candidates(
    snapshot: StreamSnapshot,
    kind: WorkKind,
    preferences: StreamPreferenceValues,
    *,
    view: StreamView,
    today: date,
) -> list[StreamWork]:
    """One type's works of a view, in its order, on the person's genres and platforms.

    The genres keep their independent namespaces; a work is kept when one of its admitted
    regional offers is a favourite platform (any, when none is chosen). Read by tonight's pick
    and by the feed's releases (ADR-422).

    Args:
        snapshot: One immutable regional generation.
        kind: The type read.
        preferences: Stored choices, detached from their session.
        view: The selection's view.
        today: Calendar date in the snapshot's country.

    Returns:
        The works, in the view's order.
    """
    genres = (
        preferences.favorite_stream_movie_genres
        if kind == "movie"
        else preferences.favorite_stream_tv_genres
    )
    query = StreamQuery(
        country=snapshot.country,
        language=snapshot.language,
        kind=kind,
        view=view,
        genres=tuple(GenreRef(kind=kind, tmdb_id=value) for value in genres),
    )
    platforms = frozenset(preferences.favorite_stream_platforms)
    return [
        work
        for work in select_stream(query, snapshot, today=today).works
        if work.availability is not None
        and (
            not platforms
            or platforms.intersection(
                offer.platform for offer in admitted_platforms(work.ref, work.availability)
            )
        )
    ]


def _pick_kind(
    snapshot: StreamSnapshot,
    kind: WorkKind,
    preferences: StreamPreferenceValues,
    kept: frozenset[WorkRef],
    today: date,
) -> StreamWork | None:
    """Keep the shared view's order and the genres' independent namespaces."""
    candidates = stream_candidates(
        snapshot, kind, preferences, view=preferences.stream_view, today=today
    )
    saved = next((work for work in candidates if work.ref in kept), None)
    return saved or next(
        (work for work in candidates if has_credible_rating(work)),
        None,
    )


def pick_stream_tonight(
    snapshot: StreamSnapshot,
    *,
    kept_refs: Sequence[WorkRef],
    preferences: StreamPreferenceValues,
    now: datetime,
    today: date,
) -> StreamTonight:
    """Select only fresh, regionally admitted works; retain partial-source evidence.

    Args:
        snapshot: One immutable regional generation.
        kept_refs: The account's typed watchlist identities.
        preferences: Stored choices, detached from their database session.
        now: Aware instant used for every dependency's deadline.
        today: Calendar date in the selected country's zone.

    Returns:
        At most one movie and one series, or an explicit source state.
    """
    if snapshot.coverage != "supported":
        return StreamTonight(state="unavailable")
    if not snapshot.is_fresh(now):
        return StreamTonight(state="stale", fresh_until=snapshot.fresh_until)
    kept = frozenset(kept_refs)
    kinds: tuple[WorkKind, ...] = (
        (preferences.stream_kind,) if preferences.stream_kind else ("movie", "tv")
    )
    picks = []
    for kind in kinds:
        work = _pick_kind(snapshot, kind, preferences, kept, today)
        if work is not None:
            picks.append(
                StreamTonightPick(
                    work=work_response(work), source="kept" if work.ref in kept else "selection"
                )
            )
    return StreamTonight(
        state="used" if picks else "empty",
        picks=tuple(picks),
        complete=not snapshot.failed_sources,
        fresh_until=snapshot.fresh_until,
    )


async def read_stream_tonight(
    *,
    code: str,
    language: Language,
    now: datetime,
    today: date,
    kept_refs: Sequence[WorkRef],
    preferences: StreamPreferenceValues,
) -> StreamTonight:
    """Read existing facts only; home and Tonight never start catalogue preparation."""
    started = monotonic()
    try:
        redis = await get_redis_cache()
        snapshot = await read_snapshot(redis, country=code, language=language)
    except RedisError:
        logger.warning("media_stream_tonight_unavailable")
        return StreamTonight(state="unavailable")
    if snapshot is None:
        return StreamTonight()
    now = now.astimezone(UTC) + timedelta(seconds=max(0.0, monotonic() - started))
    return pick_stream_tonight(
        snapshot, kept_refs=kept_refs, preferences=preferences, now=now, today=today
    )

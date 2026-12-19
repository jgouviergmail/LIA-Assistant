"""The titles a person keeps, as a discussion reads them: an intention, never a viewing.

The films and series of both lists (the cinema's and the Stream's), read for one account
from the list's own table: the snapshot kept with each title (its names, its release date)
and the day it was kept. Nothing is asked of TMDB, no airing is looked up — that a kept film
airs tonight is the airing alert's to tell (ADR-401).
"""

from datetime import date, datetime
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import Select, select

from src.core.exceptions import ResourceNotFoundError
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.models import MediaWatchlistItem
from src.domains.media.works import WatchlistScope, WorkKind
from src.domains.shared.discussion_lines import evidence_lines
from src.domains.shared.discussion_sources import (
    DiscussionEvidence,
    DiscussionValue,
    SourceKey,
    SourceReadRequest,
    SourceSnapshot,
    closed_source,
    semantic_version,
)
from src.domains.shared.discussion_sql import native_discussion_page, native_page_snapshot
from src.domains.users.active_reader import require_active_owner_read
from src.infrastructure.database.session import get_db_context

#: What a kept work is, as a discussion model reads it.
_WHAT: dict[WorkKind, str] = {"movie": "film", "tv": "series"}


class KeptTitleRow(DiscussionValue):
    """One kept title as a discussion reads it: what it is, its names, when it was kept."""

    id: UUID
    recorded_at: AwareDatetime
    kind: WorkKind
    scope: WatchlistScope
    title: str
    original_title: str | None
    release_date: date | None


#: The columns a kept title is read by, in the order of :class:`KeptTitleRow`.
type _KeptColumns = tuple[UUID, datetime, WorkKind, WatchlistScope, str, str | None, date | None]


def _query(request: SourceReadRequest) -> Select[_KeptColumns]:
    row = MediaWatchlistItem
    statement = select(
        row.id,
        row.created_at.label("recorded_at"),
        row.kind,
        row.scope,
        row.title,
        row.original_title,
        row.release_date,
    ).where(row.user_id == request.owner_id)
    if request.request.reference is not None:
        prefix, identifier = request.request.reference.split(":", 1)
        if prefix != SourceKey.WATCHLIST.value:
            raise ValueError("watchlist reference source mismatch")
        statement = statement.where(row.id == UUID(identifier))
    if request.request.query is not None:
        statement = statement.where(
            row.title.icontains(request.request.query, autoescape=True)
            | row.original_title.icontains(request.request.query, autoescape=True)
        )
    if request.request.operation == "history":
        statement = statement.where(
            row.created_at >= request.window_start, row.created_at < request.window_end
        )
    return statement


def kept_title_evidence(row: KeptTitleRow, request: SourceReadRequest) -> DiscussionEvidence:
    """Project a kept title into planned evidence: what the person means to watch.

    Args:
        row: The kept title.
        request: The read.

    Returns:
        The evidence; an intention, never proof of a viewing.
    """
    lines = evidence_lines()
    frame = lines["kept_title_frame"].format(
        scope=row.scope,
        what=_WHAT[row.kind],
        title=row.title,
        original=row.original_title or "unknown",
        released=row.release_date.isoformat() if row.release_date else "unknown",
        kept_on=row.recorded_at.date().isoformat(),
    )
    return DiscussionEvidence(
        reference=f"{SourceKey.WATCHLIST.value}:{row.id}",
        source=SourceKey.WATCHLIST,
        object_id=str(row.id),
        version=semantic_version((frame,)),
        observed_at=request.now,
        recorded_at=row.recorded_at,
        assertion="planned",
        category=f"kept_{_WHAT[row.kind]}",
        excerpt=frame[: request.item_max_chars],
        excerpt_truncated=len(frame) > request.item_max_chars,
        usage_nuance=lines["kept_title_nuance"],
    )


class KeptTitleDiscussionSource:
    """The films and series the person keeps to watch."""

    async def read(self, request: SourceReadRequest) -> SourceSnapshot:
        """Read one page of kept titles, or one by reference.

        Args:
            request: The bounded read.

        Returns:
            The page, the newest kept first, with the list's exact total; closed when the
            person did not consent to the source.

        Raises:
            ValueError: The request or its reference is for another source.
            AuthorizationError: The account is inactive, or the instance switched the Media
                section off (the gateway reads it as a closed source).
            ResourceNotFoundError: A detail read names nothing the person keeps.
        """
        if request.request.source != SourceKey.WATCHLIST:
            raise ValueError("watchlist source mismatch")
        if SourceKey.WATCHLIST not in request.allowed_sources:
            return closed_source(request, disabled=True, reason="consent")
        async with get_db_context() as db:
            await require_active_owner_read(db, request.owner_id)
            await require_capability_fresh(db, PlatformCapability.MEDIA)
            page = await native_discussion_page(
                db,
                request.owner_id,
                _query(request),
                limit=request.item_limit,
                after_id=UUID(request.cursor) if request.cursor else None,
            )
        rows = tuple(KeptTitleRow.model_validate(value) for value in page.rows)
        if request.request.operation == "detail" and not rows:
            raise ResourceNotFoundError("watchlist", request.request.reference)
        items = tuple(kept_title_evidence(row, request) for row in rows[: request.item_limit])
        return native_page_snapshot(request, page, items)


__all__ = ["KeptTitleDiscussionSource", "KeptTitleRow", "kept_title_evidence"]

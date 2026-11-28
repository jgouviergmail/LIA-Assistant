"""The person's week in a private workspace, as one discussion evidence (owner rule 2026-11-18).

A proactive discussion may read what the person did in Focus or Theatre — how
many sessions, how long, and for Focus under which titles — as ONE indivisible
signal: the week's summary rendered by ``private_sessions``, never a session's
words. Each workspace is its own source, consented to separately (a discussion
reads nothing the person did not tick).

A rehearsal's title never reaches a discussion: an opening is announced by a
notification that shows on a locked screen, and a rehearsal is named after a
difficult conversation.

It lives beside the readers' composition, not in ``domains/shared``: it reads the
account (``users``), and ``users`` already imports the shared seams.
"""

from sqlalchemy import select

from src.core.read_budget import mark_read_opened
from src.core.time_utils import resolve_zone
from src.domains.shared.discussion_lines import evidence_lines
from src.domains.shared.discussion_sources import (
    DiscussionEvidence,
    SourceKey,
    SourceReadRequest,
    SourceSnapshot,
    closed_source,
    semantic_version,
    source_snapshot,
)
from src.domains.shared.private_sessions import SessionKind, read_sessions, render_sessions
from src.domains.users.active_reader import require_active_owner_read
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context


class PrivateSessionDiscussionSource:
    """One private workspace's week, read as a single signal."""

    def __init__(self, kind: SessionKind, key: SourceKey, *, titles: bool) -> None:
        """Bind the adapter to its workspace.

        Args:
            kind: The workspace read.
            key: The discussion source it serves.
            titles: Whether the week names its titles.
        """
        self._kind = kind
        self._key = key
        self._titles = titles

    async def read(self, request: SourceReadRequest) -> SourceSnapshot:
        """Read the week of the workspace as one dated signal.

        Args:
            request: The bounded read; only ``recent`` is served.

        Returns:
            The week; closed when not consented, switched off or not the read it
            serves, unavailable when the workspace could not be read, empty when
            nothing was done this week. A workspace whose reader ran marks the read
            opened, which is what files its consultation.

        Raises:
            ValueError: The request is for another source.
        """
        if request.request.source != self._key:
            raise ValueError(f"{self._key.value} source mismatch")
        if self._key not in request.allowed_sources:
            return closed_source(request, disabled=True, reason="consent")
        if request.request.operation != "recent":
            return closed_source(request, disabled=False, reason="malformed")
        async with get_db_context() as db:
            await require_active_owner_read(db, request.owner_id)
            zone = resolve_zone(
                await db.scalar(select(User.timezone).where(User.id == request.owner_id))
            )
        summary = await read_sessions(self._kind, request.owner_id, now=request.now)
        if summary.status == "disabled":
            return closed_source(request, disabled=True, reason="feature")
        # The workspace's own reader ran: the read is filed in the consultation register, as
        # every native source's is — answered, or failed when it could not be read. A workspace
        # switched off opened nothing, and files nothing (ADR-263).
        mark_read_opened(request.owner_id)
        if summary.status == "unavailable":
            return source_snapshot(
                request, status="unavailable", reason="provider", coverage_kind="signal"
            )
        if summary.status == "empty":
            return source_snapshot(
                request, status="empty", complete=True, total=0, coverage_kind="signal"
            )
        frame = "\n".join(render_sessions(summary, tz=zone, titles=self._titles))
        if len(frame) > request.item_max_chars:
            return closed_source(request, disabled=False, reason="budget")
        item = DiscussionEvidence(
            reference=f"{self._key.value}:week",
            source=self._key,
            object_id="week",
            version=semantic_version((frame,)),
            excerpt=frame,
            observed_at=request.now,
            recorded_at=max((group.last_at for group in summary.groups), default=None),
            assertion="observed",
            derived=True,
            usage_nuance=evidence_lines()["private_sessions_nuance"],
        )
        return source_snapshot(
            request,
            status="ok",
            items=(item,),
            complete=True,
            total=1,
            coverage_kind="signal",
        )

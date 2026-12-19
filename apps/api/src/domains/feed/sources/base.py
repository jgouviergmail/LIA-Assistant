"""What a source of the feed is, and what it answers (ADR-422).

A source is ONE module per kind. It says whether it is offered to this person now
(``available``: the capability and the person's own switch, read at the call — a source not
offered brings neither card nor filter), and draws its cards (``read``). A REMOTE source reaches a
provider: it does so in ``prepare``, at an update only, and the JSON it returns is kept until the
next update; its ``read`` then draws the cards from that kept answer without any I/O. A LOCAL
source reads LIA's own records in ``read``, at every update and every display — one source after
the other, each on its own short session (ADR-304).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, ClassVar, Protocol
from zoneinfo import ZoneInfo

from pydantic import JsonValue

from src.core.config import settings
from src.core.i18n import normalize_language
from src.core.i18n_types import Language
from src.core.time_utils import resolve_user_timezone
from src.domains.feed.constants import FeedKind
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.schemas import FeedCardDraft, SourceNote, SourceStatus

if TYPE_CHECKING:
    from src.domains.users.models import User


@dataclass(frozen=True, slots=True)
class SourceContext:
    """What every source reads for: whose feed, where and when, how far back, how many."""

    user: User
    zone: ZoneInfo
    language: Language
    now: datetime
    since: datetime
    preferences: FeedPreferences
    cap: int

    @property
    def upcoming_until(self) -> datetime:
        """The end of the « coming » window of events, tasks, reminders and routines."""
        return self.now + timedelta(hours=settings.feed_upcoming_hours)


def source_context(user: User, preferences: FeedPreferences, now: datetime) -> SourceContext:
    """The context of one update or one display.

    Args:
        user: The account.
        preferences: Its feed preferences.
        now: The instant of the read (UTC).

    Returns:
        The context every source reads for.
    """
    return SourceContext(
        user=user,
        zone=resolve_user_timezone(user),
        language=normalize_language(getattr(user, "language", None)),
        now=now,
        since=now - timedelta(days=preferences.depth_days),
        preferences=preferences,
        cap=settings.feed_source_cap,
    )


@dataclass(frozen=True, slots=True)
class SourceResult:
    """What one source answered: its cards, its exact total, its cut, its status (ADR-292)."""

    kind: FeedKind
    status: SourceStatus
    cards: tuple[FeedCardDraft, ...] = ()
    total: int | None = None
    truncated: bool = False
    note: SourceNote | None = None

    @classmethod
    def unavailable(cls, kind: FeedKind) -> SourceResult:
        """The source could not be read: no card, no total — never « nothing found »."""
        return cls(kind=kind, status="unavailable")


def capped(kind: FeedKind, drafts: Sequence[FeedCardDraft], total: int, cap: int) -> SourceResult:
    """A source's answer: at most ``cap`` cards, its exact total beside them, a cut said.

    Args:
        kind: The source's kind.
        drafts: Its cards, in the source's own order (the first are kept).
        total: The exact count of what the source holds for the window.
        cap: The most cards the source may bring.

    Returns:
        The answer, ``used`` when it brings a card and ``empty`` otherwise.
    """
    kept = tuple(drafts[:cap])
    return SourceResult(
        kind=kind,
        status="used" if kept else "empty",
        cards=kept,
        total=total,
        truncated=total > len(kept),
    )


class FeedSource(Protocol):
    """One kind's source."""

    kind: ClassVar[FeedKind]
    remote: ClassVar[bool]

    async def available(self, ctx: SourceContext) -> bool:
        """Whether this person is offered the kind now (capability, own switch)."""
        ...

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """The source's act at an update: a remote one's provider read, whose JSON is kept until
        the next; a local one's request that another domain prepare what it reads (Media's
        guide and catalogue), nothing kept."""
        ...

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The cards: from LIA's records (local) or from the kept answer (remote)."""
        ...


class LocalSource:
    """Base of a source that reads LIA's own records: it keeps nothing between updates."""

    remote: ClassVar[bool] = False

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """A local source keeps nothing; one whose records another domain prepares asks it to."""
        return None


class RemoteSource:
    """Base of a source that reaches a provider in ``prepare``, at an update only."""

    remote: ClassVar[bool] = True

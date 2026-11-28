"""What a person did in their private workspaces lately, as LIA's own context may know it.

Focus sessions and Theatre rehearsals are private: what was typed, exchanged,
reviewed, noted or attached there never leaves its domain. The owner decided
(2026-11-18) that LIA's own context may still know that the person practised —
HOW MANY times, HOW LONG, under WHICH TITLE — so a notification, a greeting or
the radio can speak of it. This module is that boundary, and it is drawn by its
TYPES: a reader hands over a title, an instant and a number of seconds, because
nothing else is modelled here. A field added to :class:`SessionItem` is a field
every surface could quote.

Two rules of the owner's shape the summary: the window is ONE WEEK, and
identical titles are told ONCE — a count and a total, never the same title
listed session after session.

``focus`` and ``training`` are imported by no other domain: each OFFERS its
reader here (``install_session_reader``), the boot installs both and refuses an
incomplete registry, exactly as ``portrait_sources`` does. Nothing here imports
anything from a domain.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from functools import lru_cache
from typing import Final, Literal, Protocol
from uuid import UUID

import structlog

from src.core.constants import (
    PRIVATE_SESSIONS_READ_MAX,
    PRIVATE_SESSIONS_TITLE_MAX_CHARS,
    PRIVATE_SESSIONS_TITLES_MAX,
    PRIVATE_SESSIONS_WINDOW_DAYS,
)
from src.core.prompt_store import parse_prompt_sections, read_prompt_file

logger = structlog.get_logger(__name__)

SessionKind = Literal["focus", "theatre"]
#: The closed vocabulary: one reader each, or the boot refuses.
SESSION_KINDS: Final[tuple[SessionKind, ...]] = ("focus", "theatre")
#: Why a summary has (or has not) something to tell: « found nothing » is not
#: « did not look » nor « could not look » (ADR-292).
SummaryStatus = Literal["used", "empty", "disabled", "unavailable"]

_ELLIPSIS: Final = "…"
#: What a measured time under half a minute reads as: never « 0 min », never « 1 min ».
_UNDER_A_MINUTE: Final = "< 1 min"
_WEEKDAYS: Final = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True, slots=True)
class SessionItem:
    """One session, as its own domain reports it: nothing of its words but the title.

    Attributes:
        title: The title the person gave it.
        started_at: When it started.
        seconds: How long it lasted, or None when nobody measured it.
    """

    title: str
    started_at: datetime
    seconds: int | None


@dataclass(frozen=True, slots=True)
class SessionReading:
    """What a domain read for a window.

    Attributes:
        total: The EXACT number of sessions in the window.
        items: The most recent ones, newest first, at most the bound asked.
    """

    total: int
    items: tuple[SessionItem, ...]


class SessionReader(Protocol):
    """A workspace's own reader, offered to the rest of the application."""

    async def __call__(
        self, *, user_id: UUID, since: datetime, limit: int
    ) -> SessionReading | None:
        """The person's sessions started since ``since``; None when the workspace is switched off."""
        ...


@dataclass(frozen=True, slots=True)
class TitleGroup:
    """Every session of the window that bears one title.

    Attributes:
        title: The title, as its most recent session spells it.
        count: How many sessions bear it.
        seconds: Their known durations added up, or None when none is known.
        last_at: When the most recent one started.
    """

    title: str
    count: int
    seconds: int | None
    last_at: datetime


@dataclass(frozen=True, slots=True)
class SessionsSummary:
    """One workspace over the window, ready for any surface to tell.

    Attributes:
        kind: The workspace.
        status: Whether there is something to tell, and why not otherwise.
        window_days: The window, in days.
        total: The exact number of sessions in the window.
        seconds: The known durations of the sessions read, added up; None when
            none is known.
        groups: The titles, most recent first, each told once.
        other_titles: The distinct titles beyond those named.
        unread: The sessions of the window beyond the ones read.
    """

    kind: SessionKind
    status: SummaryStatus
    window_days: int
    total: int = 0
    seconds: int | None = None
    groups: tuple[TitleGroup, ...] = ()
    other_titles: int = 0
    unread: int = 0


_READERS: dict[SessionKind, SessionReader] = {}


def install_session_reader(kind: SessionKind, reader: SessionReader) -> None:
    """Let a workspace offer its reader.

    Idempotent for the SAME reader (a module imported twice installs twice); a
    different reader for an installed workspace is a genuine conflict.

    Args:
        kind: One of :data:`SESSION_KINDS`.
        reader: The workspace's reader.

    Raises:
        RuntimeError: Unknown workspace, or a second reader for one.
    """
    if kind not in SESSION_KINDS:
        raise RuntimeError(f"private workspace {kind!r} is not one of {SESSION_KINDS}")
    installed = _READERS.get(kind)
    if installed is not None and installed is not reader:
        raise RuntimeError(f"private workspace {kind!r} already has a reader; refusing a second")
    _READERS[kind] = reader


def assert_session_readers_complete() -> None:
    """Refuse a registry that does not read every declared workspace.

    Raises:
        RuntimeError: Naming the workspaces nobody reads.
    """
    missing = [kind for kind in SESSION_KINDS if kind not in _READERS]
    if missing:
        raise RuntimeError(f"private workspaces nobody reads: {missing}")


def _title_key(title: str) -> str:
    """What makes two titles the same one: their words, whatever the case and the spacing."""
    return " ".join(title.split()).casefold()


def group_by_title(items: Sequence[SessionItem]) -> list[TitleGroup]:
    """Tell each title once: how many sessions bear it, their time, the latest one.

    Args:
        items: The sessions, in any order.

    Returns:
        One group per title, most recent first.
    """
    grouped: dict[str, list[SessionItem]] = {}
    for item in items:
        grouped.setdefault(_title_key(item.title), []).append(item)
    groups = []
    for sessions in grouped.values():
        latest = max(sessions, key=lambda session: session.started_at)
        timed = [session.seconds for session in sessions if session.seconds is not None]
        groups.append(
            TitleGroup(
                title=" ".join(latest.title.split()),
                count=len(sessions),
                seconds=sum(timed) if timed else None,
                last_at=latest.started_at,
            )
        )
    return sorted(groups, key=lambda group: group.last_at, reverse=True)


async def read_sessions(kind: SessionKind, user_id: UUID, *, now: datetime) -> SessionsSummary:
    """One workspace over the last week, never raising.

    Args:
        kind: The workspace.
        user_id: The person.
        now: The instant the window ends at.

    Returns:
        The summary: ``used`` with its figures, ``empty``, ``disabled`` when the
        workspace is switched off, ``unavailable`` when it could not be read —
        a blind source is named, never read as empty.
    """
    days = PRIVATE_SESSIONS_WINDOW_DAYS
    try:
        reading = await _READERS[kind](
            user_id=user_id, since=now - timedelta(days=days), limit=PRIVATE_SESSIONS_READ_MAX
        )
    except Exception as exc:  # noqa: BLE001 - a context source never costs its surface
        logger.warning("private_sessions_unavailable", kind=kind, error_type=type(exc).__name__)
        return SessionsSummary(kind=kind, status="unavailable", window_days=days)
    if reading is None:
        return SessionsSummary(kind=kind, status="disabled", window_days=days)
    if reading.total == 0:
        return SessionsSummary(kind=kind, status="empty", window_days=days)
    groups = group_by_title(reading.items)
    timed = [item.seconds for item in reading.items if item.seconds is not None]
    return SessionsSummary(
        kind=kind,
        status="used",
        window_days=days,
        total=reading.total,
        seconds=sum(timed) if timed else None,
        groups=tuple(groups[:PRIVATE_SESSIONS_TITLES_MAX]),
        other_titles=max(len(groups) - PRIVATE_SESSIONS_TITLES_MAX, 0),
        unread=max(reading.total - len(reading.items), 0),
    )


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The scaffolds (``key|template``), read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file("private_sessions_lines"), 2))


def _duration(seconds: int) -> str:
    """A duration as a model reads it: hours and minutes, never a bare number of seconds."""
    minutes = round(seconds / 60)
    if minutes == 0:
        return _UNDER_A_MINUTE
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest:02d} min" if hours else f"{rest} min"


def _quoted(title: str, untitled: str) -> str:
    """A title as ONE bounded line that cannot close its own quotes."""
    flat = " ".join(title.replace('"', "'").split())
    if not flat:
        return untitled
    if len(flat) <= PRIVATE_SESSIONS_TITLE_MAX_CHARS:
        return flat
    return flat[: PRIVATE_SESSIONS_TITLE_MAX_CHARS - 1].rstrip() + _ELLIPSIS


def _day(instant: datetime, tz: tzinfo) -> str:
    """The person's own day for an instant, with its weekday."""
    local = instant.astimezone(tz)
    return f"{local:%Y-%m-%d} ({_WEEKDAYS[local.weekday()]})"


def render_sessions(summary: SessionsSummary, *, tz: tzinfo, titles: bool = True) -> list[str]:
    """The lines a model reads about one workspace; nothing when there is nothing to tell.

    The ONE rendering: every surface tells the same figures in the same words.

    Args:
        summary: The workspace's week.
        tz: The person's timezone, for the day a session is dated on.
        titles: False for a surface that must not quote a title (a push
            notification shows on a locked screen): the figures alone.

    Returns:
        The header, then one line per title, then what was left out.
    """
    if summary.status != "used":
        return []
    lines = _lines()
    kind = summary.kind
    if summary.seconds is None:
        header = lines[f"{kind}_header_untimed"].format(
            days=summary.window_days, count=summary.total
        )
    else:
        header = lines[f"{kind}_header"].format(
            days=summary.window_days, count=summary.total, duration=_duration(summary.seconds)
        )
    if not titles:
        return [header]
    rendered = [header]
    for group in summary.groups:
        title = _quoted(group.title, lines["untitled"])
        date = _day(group.last_at, tz)
        if group.seconds is None:
            rendered.append(
                lines[f"{kind}_group_untimed"].format(title=title, count=group.count, date=date)
            )
        else:
            rendered.append(
                lines[f"{kind}_group"].format(
                    title=title, count=group.count, duration=_duration(group.seconds), date=date
                )
            )
    if summary.other_titles:
        rendered.append(lines["other_titles"].format(count=summary.other_titles))
    if summary.unread:
        rendered.append(lines["unread"].format(count=summary.unread))
    return rendered


__all__ = [
    "SESSION_KINDS",
    "SessionItem",
    "SessionKind",
    "SessionReader",
    "SessionReading",
    "SessionsSummary",
    "SummaryStatus",
    "TitleGroup",
    "assert_session_readers_complete",
    "group_by_title",
    "install_session_reader",
    "read_sessions",
    "render_sessions",
]

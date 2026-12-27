"""What a resident reads first at each wake (spec 2026-12-22, « The wake »).

The present instant in the account's own zone, why it woke, how the previous session
ended and what it left itself, what arrived since its last reading (the exact count, the
first ones whole, the cut stated), what waits for its answer, where it may speak, its
notebook, and the bounds the code holds. One fact, one line, and a line only when its fact
exists — every word comes from ``resident_wake_lines.txt``, and every instant is written
by the one door that dates a message for a model (``message_view``, ADR-381).

The packet's own lines start at the margin; every text it QUOTES (an arrival, a waiting
question, a note, the line it left itself, a title, a name) is set in after its first line
(``charter.set_in``), so that no line of a message can pass for a line of the packet.

Two halves, so that the composition is proven without a database: :func:`read_wake_facts`
reads (a short session for the account's own rows, closed before the door and the
ceilings are asked: nothing is held across a wait, ADR-304), :func:`render_wake_packet`
writes.

**The mark is the newest arrival it counted, never the clock.** ``last_read_at`` is moved
by :func:`mark_read`, from this module alone, and only what was written after it arrives.
A message is dated when its row is written and seen when its transaction commits: a mark
set from the clock would leave behind it a message written before the reading and
committed after. So the mark is the instant of the newest arrival the reading counted
(:func:`mark_after`): everything it counted is behind the mark, never announced twice,
and whatever is written later is ahead of it, however late it commits. Two bounds
complete it. Two archives that overlap may commit out of order, so a reading whose
newest arrival is younger than ``RESIDENT_READ_SETTLE_SECONDS`` waits for it to be that
old and reads again, once (:func:`read_settled_arrivals`). And the mark never trails the
clock by more than ``RESIDENT_READ_TRAIL_SECONDS``, so the read of an account nothing
arrives for stays bounded. What is still left behind a mark: a message whose transaction
stays open longer than the settling time while a later arrival commits and is read, or
longer than the trail — an archive writes its row and commits in one short transaction
(ADR-304), and the server ends a transaction left open long before the trail.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_LIST_DEFAULT_LIMIT,
    RESIDENT_READ_SETTLE_SECONDS,
    RESIDENT_READ_TRAIL_SECONDS,
)
from src.core.conversation_target import ConversationKind
from src.core.exceptions import CacheError
from src.core.i18n import normalize_language
from src.core.security.utils import decrypt_data
from src.core.time_utils import resolve_user_timezone
from src.domains.conversations.catalogue_repository import ConversationCatalogueRepository
from src.domains.resident.charter import set_in, wake_line
from src.domains.resident.models import Resident
from src.domains.resident.notebook import Notebook, notebook_size
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitService
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.message_view import present_label, written_stamp
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.owner_identity_reader import read_owner_identity
from src.infrastructure.resident.assistant_gateway import (
    Arrivals,
    WaitingCard,
    get_resident_gateway,
)

logger = get_logger(__name__)

#: The statuses of the ceilings' verdict that say one is close without having refused.
_CLOSE = frozenset({UsageLimitStatus.WARNING, UsageLimitStatus.CRITICAL})
_MAIN = "main"
#: How a discussion is named in a line: `main`, or its id.
type _Where = Callable[[UUID], str]


class NoAccountToWakeError(LookupError):
    """The account has no row to wake: never declared lived in, or removed since."""


@dataclass(frozen=True, slots=True)
class Discussion:
    """One discussion of the account, as a gesture names it.

    Attributes:
        conversation_id: Its id — what a gesture names an annex by.
        revision: The generation that was read: a reset since is said, never crossed.
        title: Its title; None for an annex not yet titled. The main one carries the
            application's own, which no gesture uses: it is named `main`.
        main: Whether it is the account's main discussion.
    """

    conversation_id: UUID
    revision: int
    title: str | None
    main: bool


@dataclass(frozen=True, slots=True)
class WakeFacts:
    """Everything a wake packet says, read once.

    Attributes:
        now: The instant of the wake.
        zone: The account's display zone.
        language: The account's language, as LIA answers in it.
        name: The name the account states, or None when it states none.
        addresses: The account's own addresses.
        trigger: Why it woke.
        previous_ending: How the previous session ended; None at the first one.
        previous_ended_at: When it ended.
        line: The sentence it left itself for this wake, if it left one.
        arrivals: What LIA wrote to the account since the last reading: what
            :func:`mark_read` takes, with ``now``, once the packet has been read.
        waiting: What waits for an answer in each discussion; None when it could not
            be read (never « nothing waits »).
        discussions: The account's discussions, the main one first.
        notes: The notebook, whole.
        ceiling_close: Whether a spend ceiling of the account is close.
    """

    now: datetime
    zone: ZoneInfo
    language: str
    name: str | None
    addresses: tuple[str, ...]
    trigger: WakeTrigger
    previous_ending: SessionEnd | None
    previous_ended_at: datetime | None
    line: str | None
    arrivals: Arrivals
    waiting: tuple[WaitingCard, ...] | None
    discussions: tuple[Discussion, ...]
    notes: tuple[str, ...]
    ceiling_close: bool


async def own_discussions(db: AsyncSession, user_id: UUID) -> tuple[Discussion, ...]:
    """Every active discussion of the account, the main one first, page after page.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        Its discussions; empty for an account that never spoke.
    """
    repository = ConversationCatalogueRepository(db)
    # By id: a discussion opened between two pages shifts them, and is listed once.
    found: dict[UUID, Discussion] = {}
    read = 0
    while True:
        rows, total = await repository.list_owned(
            user_id, limit=CONVERSATION_LIST_DEFAULT_LIMIT, offset=read
        )
        read += len(rows)
        for row in rows:
            found.setdefault(
                row.id,
                Discussion(row.id, row.revision, row.title, row.kind == ConversationKind.MAIN),
            )
        if not rows or read >= total:
            return tuple(found.values())


async def read_settled_arrivals(user_id: UUID, since: datetime, now: datetime) -> Arrivals:
    """What arrived since the last reading, read once its newest message has settled.

    Args:
        user_id: The lived-in account.
        since: The mark the last reading left.
        now: The instant of this reading.

    Returns:
        What arrived — read again, once, when the newest message was younger than the
        settling time (see the module's note).
    """
    gateway = get_resident_gateway()
    shown = settings.resident_arrivals_shown
    arrived = await gateway.arrivals(user_id, since, shown)
    if arrived.newest is None:
        return arrived
    unsettled = arrived.newest + timedelta(seconds=RESIDENT_READ_SETTLE_SECONDS) - now
    if unsettled <= timedelta(0):
        return arrived
    # No session is open here: the wait holds nothing (ADR-304).
    await asyncio.sleep(unsettled.total_seconds())
    return await gateway.arrivals(user_id, since, shown)


async def read_wake_facts(user_id: UUID, trigger: WakeTrigger, now: datetime) -> WakeFacts:
    """Read what the wake packet says.

    Args:
        user_id: The lived-in account.
        trigger: Why it wakes.
        now: The instant of the wake.

    Returns:
        The facts. What waits is None when the question store cannot be read.

    Raises:
        NoAccountToWakeError: The account was never declared lived in, or left since.
    """
    async with get_db_context() as db:
        resident = await ResidentRepository(db).get(user_id)
        account = await db.get(User, user_id)
        if resident is None or account is None:
            raise NoAccountToWakeError("no lived-in account to wake")
        identity = await read_owner_identity(db, user_id)
        discussions = await own_discussions(db, user_id)
        notes = tuple(await Notebook(db, user_id).notes())
        zone = resolve_user_timezone(account)
        language = normalize_language(account.language)
        since, line = resident.last_read_at, _line_of(resident)
        ending, ended_at = resident.last_ending, resident.last_ended_at

    arrived = await read_settled_arrivals(user_id, since, now)
    try:
        waiting: tuple[WaitingCard, ...] | None = await get_resident_gateway().waiting(user_id)
    except CacheError:
        # Said in the packet, never read as « nothing waits ».
        logger.warning("resident_waiting_unread", user_id=str(user_id))
        waiting = None
    verdict = await UsageLimitService.check_user_allowed(user_id)
    return WakeFacts(
        now=now,
        zone=zone,
        language=language,
        name=identity.full_name,
        addresses=identity.addresses,
        trigger=trigger,
        previous_ending=ending,
        previous_ended_at=ended_at,
        line=line,
        arrivals=arrived,
        waiting=waiting,
        discussions=discussions,
        notes=notes,
        ceiling_close=verdict.status in _CLOSE,
    )


def _line_of(resident: Resident) -> str | None:
    """The sentence the resident left itself, or None when it left none or it cannot be read."""
    if resident.rest_line_encrypted is None:
        return None
    try:
        return decrypt_data(resident.rest_line_encrypted) or None
    except ValueError:
        logger.warning("resident_rest_line_unreadable", user_id=str(resident.user_id))
        return None


def render_wake_packet(facts: WakeFacts) -> str:
    """Write the packet. Pure.

    Args:
        facts: What was read.

    Returns:
        The text the resident reads first, one fact per line.
    """
    names = {one.conversation_id: _MAIN for one in facts.discussions if one.main}

    def where(conversation_id: UUID) -> str:
        return names.get(conversation_id, str(conversation_id))

    lines = [
        wake_line("now", now=present_label(facts.zone, facts.now)),
        wake_line(
            "account" if facts.name else "account_unnamed",
            name=set_in(facts.name or ""),
            addresses=", ".join(facts.addresses),
            language=facts.language,
        ),
        wake_line(f"woke_{facts.trigger.value}"),
    ]
    if facts.previous_ending is not None and facts.previous_ended_at is not None:
        lines.append(
            wake_line(
                "previous",
                ago=_ago(facts.now - facts.previous_ended_at),
                ending=wake_line(f"ending_{facts.previous_ending.value}"),
            )
        )
    if facts.line:
        lines.append(wake_line("line", line=set_in(facts.line)))
    lines.append("")
    lines.extend(_arrivals_lines(facts.arrivals, facts.zone, where))
    lines.append("")
    lines.extend(_waiting_lines(facts.waiting, where))
    lines.append("")
    lines.extend(_discussions_lines(facts.discussions))
    lines.append("")
    lines.extend(_notebook_lines(facts.notes))
    lines.append("")
    lines.append(
        wake_line(
            "bounds",
            max_steps=settings.resident_max_steps_per_session,
            min_rest_seconds=settings.resident_min_rest_seconds,
            max_rest_seconds=settings.resident_max_rest_seconds,
        )
    )
    if facts.ceiling_close:
        lines.append(wake_line("ceiling_close"))
    return "\n".join(lines)


def _ago(elapsed: timedelta) -> str:
    """How long ago, counted on absolute instants: minutes, hours and minutes, or days and hours."""
    minutes = max(int(elapsed.total_seconds()) // 60, 0)
    if minutes < 60:
        return wake_line("ago_minutes", minutes=minutes)
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return wake_line("ago_hours", hours=hours, minutes=minutes)
    days, hours = divmod(hours, 24)
    return wake_line("ago_days", days=days, hours=hours)


def _arrivals_lines(arrivals: Arrivals, zone: ZoneInfo, where: _Where) -> list[str]:
    if arrivals.total == 0:
        return [wake_line("arrivals_none")]
    shown = len(arrivals.shown)
    head = (
        wake_line("arrivals_all", total=arrivals.total)
        if shown >= arrivals.total
        else wake_line("arrivals_cut", total=arrivals.total, shown=shown)
    )
    return [
        head,
        *(
            wake_line(
                "arrival",
                stamp=written_stamp(one.written_at, zone),
                discussion=where(one.conversation_id),
                text=set_in(one.text),
            )
            for one in arrivals.shown
        ),
    ]


def _waiting_lines(waiting: tuple[WaitingCard, ...] | None, where: _Where) -> list[str]:
    if waiting is None:
        return [wake_line("waiting_unread")]
    if not waiting:
        return [wake_line("waiting_none")]
    lines = [wake_line("waiting_head")]
    for card in waiting:
        if card.in_words:
            lines.append(
                wake_line(
                    "waiting_in_words",
                    discussion=where(card.conversation_id),
                    question=set_in(card.question),
                )
            )
        else:
            lines.append(
                wake_line(
                    "waiting_card",
                    discussion=where(card.conversation_id),
                    question_id=card.question_id,
                    answers=", ".join(answer.value for answer in card.answers),
                    question=set_in(card.question),
                )
            )
    return lines


def _discussions_lines(discussions: tuple[Discussion, ...]) -> list[str]:
    if not discussions:
        return [wake_line("discussions_none")]
    lines = [wake_line("discussions_head")]
    for one in discussions:
        if one.main:
            lines.append(wake_line("discussion_main"))
        elif one.title:
            lines.append(
                wake_line("discussion_annex", id=one.conversation_id, title=set_in(one.title))
            )
        else:
            lines.append(wake_line("discussion_untitled", id=one.conversation_id))
    return lines


def _notebook_lines(notes: tuple[str, ...]) -> list[str]:
    limit = settings.resident_notebook_max_chars
    if not notes:
        return [wake_line("notebook_empty", limit=limit)]
    return [
        wake_line("notebook_head", size=notebook_size(notes), limit=limit),
        *(
            wake_line("note", number=number, text=set_in(note))
            for number, note in enumerate(notes, 1)
        ),
    ]


def mark_after(read: Arrivals, now: datetime) -> datetime:
    """The mark a reading leaves (see the module's note). Pure.

    Args:
        read: What the reading counted.
        now: The instant of the reading.

    Returns:
        The instant of the newest arrival counted, or the trail behind the clock when
        that is later (nothing arrived, or the newest is older than the trail).
    """
    trail = now - timedelta(seconds=RESIDENT_READ_TRAIL_SECONDS)
    return trail if read.newest is None else max(read.newest, trail)


async def mark_read(db: AsyncSession, user_id: UUID, read: Arrivals, now: datetime) -> None:
    """Record what the account's holder has read. The mark only moves forward.

    Args:
        db: The caller's session; the caller commits.
        user_id: The account.
        read: The arrivals its wake packet counted (``WakeFacts.arrivals``).
        now: The instant of that reading (``WakeFacts.now``).
    """
    mark = mark_after(read, now)
    await db.execute(
        update(Resident)
        .where(Resident.user_id == user_id, Resident.last_read_at < mark)
        .values(last_read_at=mark)
    )

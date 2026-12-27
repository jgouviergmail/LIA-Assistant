"""Bounded account-wide journal inputs, with explicit independent dialogue boundaries.

The history the consolidation reads is the account's EXCHANGE history (ADR-416
amendment 2026-12-10): the last days of what was said, kept beyond a reset or a
deletion, read as ONE block under a share of the slot's context window. The newest
exchanges that fit are kept, whole, and the block states how many of how many it holds.
Each line of the PERSON carries a reference a recurrence may cite (J7); LIA's lines
carry none. When the pass reviews what was said (``journals/cold_review.py``), the
lines said since the last review are marked: an observation needs one of them.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from functools import lru_cache
from uuid import UUID

import structlog
from sqlalchemy import case, func, select

from src.core.constants import (
    DEFAULT_USER_DISPLAY_TIMEZONE,
    JOURNAL_CONSOLIDATION_HISTORY_MESSAGE_MAX_CHARS,
)
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.conversations.exchange_history_models import ExchangeAuthor
from src.domains.conversations.exchange_period import ExchangePeriod, SaidInPeriod, read_period
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.journals.cold_review import ReviewWindow
from src.domains.journals.constants import JOURNAL_TOKEN_PROXY_MODEL
from src.domains.journals.recurrence import CitedExchange, reference
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.message_view import written_stamp
from src.infrastructure.llm.providers.token_counter import OpenAITokenCounter

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class HistoryBlock:
    """The history block the consolidation reads, and what each of its references names.

    Attributes:
        text: The block (``""`` when there is none, or the « unavailable » line).
        refs: The references of the person's lines the block SHOWS, by reference.
    """

    text: str = ""
    refs: Mapping[str, CitedExchange] = field(default_factory=dict)

    @property
    def shows_new(self) -> bool:
        """Whether the block marks a line as said since the last review."""
        return any(cited.fresh for cited in self.refs.values())


@lru_cache(maxsize=1)
def source_lines() -> dict[str, str]:
    """Read the versioned journal input scaffolds once."""
    return dict(parse_prompt_sections(read_prompt_file("journal_portrait_source_lines"), 2))


def render_usage_patterns_section(*, total: int, details: str) -> str:
    """Render exact activity totals and their local-time distribution."""
    lines = source_lines()
    return "\n".join(
        [
            lines["usage_header"],
            lines["usage_line"].format(total=total, details=details),
            lines["usage_directive"],
        ]
    )


async def build_usage_patterns_section(user_id: UUID) -> str:
    """Count visible human messages across all active discussions in one aggregate.

    The account's timezone determines the buckets. A failed read is explicitly
    unavailable; only a successful read with no messages returns an empty block.
    """
    try:
        async with get_db_context() as db:
            zone = await db.scalar(select(User.timezone).where(User.id == user_id))
            hour = func.extract(
                "hour",
                func.timezone(
                    zone or DEFAULT_USER_DISPLAY_TIMEZONE, ConversationMessage.created_at
                ),
            )
            bucket = case(
                (hour.between(5, 11), "morning"),
                (hour.between(12, 17), "afternoon"),
                (hour.between(18, 22), "evening"),
                else_="night",
            )
            rows = (
                await db.execute(
                    select(bucket, func.count(ConversationMessage.id))
                    .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
                    .where(
                        Conversation.user_id == user_id,
                        Conversation.deleted_at.is_(None),
                        ConversationMessage.role == "user",
                        ConversationMessage.hidden.is_(False),
                        ConversationMessage.created_at > datetime.now(UTC) - timedelta(days=7),
                    )
                    .group_by(bucket)
                )
            ).all()
        if not rows:
            return ""
        counts = {label: int(count) for label, count in rows}
        details = ", ".join(
            f"{label} {counts[label]}"
            for label in ("morning", "afternoon", "evening", "night")
            if counts.get(label, 0)
        )
        return render_usage_patterns_section(total=sum(counts.values()), details=details)
    except Exception as exc:
        logger.warning(
            "journal_usage_patterns_load_failed",
            user_id=str(user_id),
            error_type=type(exc).__name__,
        )
        return source_lines()["usage_unavailable"]


def _author(said: SaidInPeriod, lines: dict[str, str]) -> str:
    """Who said it, and whether LIA said it on its own."""
    if said.author is ExchangeAuthor.PERSON:
        return lines["history_author_person"]
    if said.kind:
        return lines["history_author_lia_unprompted"].format(kind=said.kind)
    return lines["history_author_lia"]


def _history_line(
    said: SaidInPeriod, *, ref: str, fresh: bool, lines: dict[str, str], zone: tzinfo
) -> str:
    """One exchange as the block writes it: its stamp, who said it, its marks, its words.

    Args:
        said: The exchange.
        ref: The reference of a line of the person's; empty for LIA's.
        fresh: Whether the line is marked as said since the last review.
        lines: The versioned scaffolds.
        zone: The person's display zone.

    Returns:
        The line.
    """
    # A cell of the lines file is read stripped: the space before a suffix is written here.
    return lines["history_item"].format(
        stamp=written_stamp(said.written_at, zone),
        author=_author(said, lines),
        ref=f" {lines['history_ref'].format(ref=ref)}" if ref else "",
        new=f" {lines['history_new']}" if fresh else "",
        content=said.words,
        cut=f" {lines['history_cut']}" if said.cut else "",
    )


def render_history_block(
    exchanges: Sequence[SaidInPeriod],
    *,
    total: int,
    replayed: int,
    days: int,
    zone: tzinfo,
    review: ReviewWindow | None = None,
) -> HistoryBlock:
    """Render exchanges as the consolidation reads them, each under its discussion.

    UUID labels cannot inject a user-supplied title into the prompt scaffold. A line
    is dated through the one door a stored row is stamped by, in the person's zone. The
    person's lines are numbered in the order the block shows them (``x1``, ``x2``…),
    and those said since the last review are marked when the pass reviews.

    Args:
        exchanges: The exchanges shown, in the order they were said.
        total: The exact number the period holds, routine turns apart.
        replayed: The exact number left out as a routine's turn.
        days: The period, in days.
        zone: The person's display zone.
        review: What this pass reviews (the lines said since the last one); None when
            it reviews nothing — no line is then marked, and nothing can be noted.

    Returns:
        The header, the directive, then each discussion and its lines; and the
        references those lines carry.
    """
    lines = source_lines()
    discussions: dict[UUID, list[SaidInPeriod]] = {}
    for said in exchanges:
        discussions.setdefault(said.conversation_id, []).append(said)
    refs: dict[str, CitedExchange] = {}
    rendered: dict[UUID, list[str]] = {}
    for identity, said_there in discussions.items():
        for said in said_there:
            ref, fresh = "", False
            if said.author is ExchangeAuthor.PERSON:
                ref = reference(len(refs) + 1)
                fresh = review is not None and review.holds(said.written_at)
                refs[ref] = CitedExchange(said.exchange_id, said.written_at, fresh)
            rendered.setdefault(identity, []).append(
                _history_line(said, ref=ref, fresh=fresh, lines=lines, zone=zone)
            )
    directive = lines["history_directive"]
    if any(cited.fresh for cited in refs.values()):
        # Said only when a line carries the mark: one instruction per content (ADR-284).
        directive = f"{directive} {lines['history_directive_review']}"
    block = [
        lines["history_header"].format(
            days=days,
            shown=len(exchanges),
            total=total,
            replayed=replayed,
            excerpt_max=JOURNAL_CONSOLIDATION_HISTORY_MESSAGE_MAX_CHARS,
            zone=getattr(zone, "key", None) or str(zone),
        ),
        directive,
    ]
    for identity, said_there_lines in rendered.items():
        block.append(lines["history_discussion"].format(identity=identity))
        block.extend(said_there_lines)
    return HistoryBlock(text="\n".join(block), refs=refs)


def _newest_that_fit(
    period: ExchangePeriod,
    *,
    days: int,
    zone: tzinfo,
    budget_tokens: int,
    review: ReviewWindow | None = None,
) -> HistoryBlock:
    """The block of the NEWEST exchanges whose rendered form fits the share, or nothing.

    The cost of a suffix grows with its length, so the longest one that fits is found
    by bisection. An exchange is kept whole or not at all, and the header states how
    many of the period's the block holds: a cut is said, never silent (ADR-185).

    Args:
        period: What the history holds of the period.
        days: The period, in days.
        zone: The person's display zone.
        budget_tokens: The share of the slot's window the block may take.
        review: What this pass reviews, or None.

    Returns:
        The block and its references; an empty one when not even its newest exchange
        fits.
    """
    counter = OpenAITokenCounter()
    read = len(period.items)

    def block(kept: int) -> HistoryBlock:
        return render_history_block(
            period.items[read - kept :],
            total=period.total,
            replayed=period.replayed,
            days=days,
            zone=zone,
            review=review,
        )

    def fits(kept: int) -> bool:
        return counter.count(block(kept).text, JOURNAL_TOKEN_PROXY_MODEL) <= budget_tokens

    if fits(read):
        return block(read)
    low, high = 0, read  # invariant: `low` fits or is 0; `high` does not fit
    while high - low > 1:
        middle = (low + high) // 2
        if fits(middle):
            low = middle
        else:
            high = middle
    logger.info(
        "journal_history_cut_at_window_share",
        kept=low,
        read=read,
        total=period.total,
        budget=budget_tokens,
    )
    return block(low) if low else HistoryBlock()


async def load_conversation_history(
    user_id: UUID,
    *,
    zone: tzinfo,
    max_days: int,
    max_exchanges: int,
    budget_tokens: int,
    until: datetime | None = None,
    review: ReviewWindow | None = None,
) -> HistoryBlock:
    """Read the last days of the account's exchange history as one block.

    The texts are bounded in SQL, so a long answer is never loaded whole. Ordering is
    deterministic even for equal instants. A history the account switched off, and a
    period in which nothing was said, give no block; a read that failed is SAID.

    Args:
        user_id: The account.
        zone: The person's display zone, in which each line is dated.
        max_days: How many days back the period starts.
        max_exchanges: The most exchanges one read loads, the newest.
        budget_tokens: The share of the slot's window the block may take.
        until: The instant the pass reads at; the period ends there, so that a line
            said while the pass runs is new to the NEXT pass and to no other. None
            reads up to now.
        review: What this pass reviews: its lines are marked. None marks nothing.

    Returns:
        The block and the references it shows: an empty block when there is none, the
        « unavailable » line (no reference) when the read failed.
    """
    try:
        async with get_db_context() as db:
            period = await read_period(
                db,
                user_id,
                since=(until or datetime.now(UTC)) - timedelta(days=max_days),
                until=until,
                limit=max_exchanges,
                words_max_chars=JOURNAL_CONSOLIDATION_HISTORY_MESSAGE_MAX_CHARS,
            )
    except Exception as exc:
        logger.warning(
            "journal_consolidation_history_load_failed",
            user_id=str(user_id),
            error_type=type(exc).__name__,
        )
        return HistoryBlock(text=source_lines()["history_unavailable"])
    if period is None or not period.items:
        return HistoryBlock()
    # Counting tokens is CPU work: off the event loop every open stream shares.
    return await asyncio.to_thread(
        _newest_that_fit,
        period,
        days=max_days,
        zone=zone,
        budget_tokens=budget_tokens,
        review=review,
    )

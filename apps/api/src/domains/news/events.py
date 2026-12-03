"""Content-free addressed News hints leave only after the outer transaction commits.

A hint tells an account's open pages « read your News records again ». A transaction
committed outside any pass sends its own. A pass that commits article by article sends ONE
per account, when it ends (`news_hints_per_pass`): sent per commit, a source's backlog made
every open page re-read its records hundreds of times a minute, until the account's read
budget refused the person's own reads (ADR-402 amendment (k)).
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Final, Literal
from uuid import UUID, uuid4

import structlog
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

from src.domains.news.models import NewsSubscription
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.cache.user_channel import publish_to_user

logger = structlog.get_logger(__name__)
_PENDING: Final = "news_pending_changes"
_LISTENING: Final = "news_change_listeners"
type Pending = dict[SessionTransaction | None, set[UUID]]
type NewsInvalidator = Callable[[UUID], Awaitable[None]]
_invalidator: NewsInvalidator | None = None


class _PassHints:
    """The accounts a pass's commits changed, told once when the pass ends."""

    __slots__ = ("closed", "owners")

    def __init__(self) -> None:
        self.owners: set[UUID] = set()
        self.closed = False


# Read in the commit listener, which SQLAlchemy runs in the committing task's context.
_PASS: ContextVar[_PassHints | None] = ContextVar("news_pass_hints", default=None)


@asynccontextmanager
async def news_hints_per_pass() -> AsyncIterator[None]:
    """Gather the hints of every commit within, and send one per account when it ends.

    A commit inside the scope, in this task or in a task it started, records its accounts.
    The scope's end, normal or not, tells each of them once: what was committed is real
    even when the pass then fails. A commit after the end, by a task the pass left running,
    is told at once, as outside any pass.

    Yields:
        Nothing: the scope only gathers.
    """
    hints = _PassHints()
    token = _PASS.set(hints)
    try:
        yield
    finally:
        _PASS.reset(token)
        hints.closed = True
        _send(hints.owners)


def configure_news_invalidator(invalidator: NewsInvalidator | None) -> None:
    """Install the passive view owner at composition time, without a domain cycle."""
    global _invalidator
    _invalidator = invalidator


def news_invalidator() -> NewsInvalidator:
    """Return the installed owner; a missing startup binding is never a silent no-op."""
    if _invalidator is None:
        raise RuntimeError("news_invalidator_not_installed")
    return _invalidator


class NewsChanged(BaseModel):
    """Hints invalidate a read; they contain neither content nor an optimistic replacement state."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    type: Literal["news_changed"] = Field(
        default="news_changed", description="Typed notification-stream signal."
    )
    user_id: UUID = Field(description="Addressed account, checked again by the browser lifetime.")
    signal_id: UUID = Field(
        default_factory=uuid4, description="Idempotent browser delivery identity."
    )
    observed_at: datetime = Field(description="UTC emission instant, not a row version.")


def arm_news_changed(db: AsyncSession, owner: UUID) -> None:
    """Coalesce per account and savepoint; a rollback cannot wake a tab into stale data."""
    session = db.sync_session
    batches: Pending = session.info.setdefault(_PENDING, {})
    transaction = session.get_nested_transaction() or session.get_transaction()
    batches.setdefault(transaction, set()).add(owner)
    if not session.info.get(_LISTENING):
        session.info[_LISTENING] = True
        event.listen(session, "after_commit", _after_commit)
        event.listen(session, "after_rollback", _after_rollback)


async def arm_source_changed(db: AsyncSession, source_id: UUID) -> None:
    """A shared raw source announces to its actual subscribers, never to a global channel."""
    await arm_sources_changed(db, (source_id,))


async def arm_sources_changed(db: AsyncSession, source_ids: tuple[UUID, ...]) -> None:
    """A bounded expiry batch reads its affected audience once, without an N+1 query loop."""
    if not source_ids:
        return
    owners = await db.scalars(
        select(NewsSubscription.user_id)
        .where(NewsSubscription.source_id.in_(source_ids))
        .distinct()
    )
    for owner in owners:
        arm_news_changed(db, owner)


def _after_commit(session: Session) -> None:
    batches: Pending | None = session.info.get(_PENDING)
    if not batches:
        return
    nested = session.get_nested_transaction()
    if nested is not None:
        batches.setdefault(nested.parent, set()).update(batches.pop(nested, set()))
        return
    session.info.pop(_PENDING, None)
    owners = {owner for batch in batches.values() for owner in batch}
    hints = _PASS.get()
    if hints is not None and not hints.closed:
        # Inside a pass: its end tells each account once.
        hints.owners.update(owners)
        return
    _send(owners)


def _send(owners: Iterable[UUID]) -> None:
    """Tell each account's pages, off the path of the code that committed."""
    accounts = set(owners)
    if not accounts:
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        logger.debug("news_change_no_event_loop", account_count=len(accounts))
        return
    for owner in accounts:
        safe_fire_and_forget(_publish(owner), name="news_changed", independent_of_graph=True)


def _after_rollback(session: Session) -> None:
    nested = session.get_nested_transaction()
    if nested is not None:
        batches: Pending = session.info.get(_PENDING, {})
        batches.pop(nested, None)
    else:
        session.info.pop(_PENDING, None)


async def _publish(owner: UUID) -> None:
    try:
        await news_invalidator()(owner)
    except Exception as exc:
        # A cache outage cannot suppress the browser's fresh, authorized DB read.
        logger.warning(
            "news_change_invalidation_failed", owner_id=str(owner), error_type=type(exc).__name__
        )
    try:
        sent = await publish_to_user(
            owner, NewsChanged(user_id=owner, observed_at=datetime.now(UTC)).model_dump(mode="json")
        )
        if not sent:
            logger.warning("news_change_not_published", owner_id=str(owner))
    except Exception as exc:
        logger.warning(
            "news_change_publish_failed", owner_id=str(owner), error_type=type(exc).__name__
        )

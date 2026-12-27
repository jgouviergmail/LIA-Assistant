"""One session of a lived-in account, from its claim to its end (spec 2026-12-22, « The session »).

A session is one wake: its model reads what the wake packet says, then makes gestures until
it rests, or until something ends it. This module holds the state — whether it may go on,
what it read, how it ended, its claim given back. The loop runs on the agents' side of the
port (``agents/api/resident_mind``), which asks :meth:`_Session.may_go_on` before every
model call: the claim still held, the account still lived in and not paused, the capability
open, no ceiling reached. A no ends the session there, with no call.

**It always gives its claim back.** Whatever ends it — its rest, a bound, a failure, a
defect, a cancellation —, the release is the last thing it does, and is finished through a
cancellation: a worker that stops closes its sessions ``abandoned``, and the accounts wake
again elsewhere. A session that rested, rested: what stops the worker after that changes
nothing of it.

**What it read is marked once a reply came back**, never before: a first call that failed
read nothing, and the next wake tells the same arrivals. A reply its provider declined came
back too: told again, what made it decline would end every wake the same way.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final

from src.core.config import settings
from src.core.i18n import language_scope
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.resident.charter import charter_values
from src.domains.resident.gestures import SessionContext, SessionCounters, build_gestures
from src.domains.resident.repository import Claimed, ResidentRepository, SessionReport
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.resident.wake_packet import (
    NoAccountToWakeError,
    WakeFacts,
    mark_read,
    read_wake_facts,
    render_wake_packet,
)
from src.domains.usage_limits.service import UsageLimitService
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_resident import (
    resident_session_duration_seconds,
    resident_sessions_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero
from src.infrastructure.resident.assistant_gateway import (
    MindOutcome,
    MindReading,
    MindRun,
    get_resident_gateway,
)

logger = get_logger(__name__)

#: What the end of its loop means for a session. A loop that was refused another call ended
#: for the reason the session itself gave (:meth:`_Session.may_go_on`).
_ENDINGS: Final[Mapping[MindOutcome, SessionEnd]] = {
    MindOutcome.BOUND: SessionEnd.STEP_CAP,
    MindOutcome.NO_GESTURE: SessionEnd.NO_GESTURE,
    MindOutcome.REFUSED: SessionEnd.REFUSED,
    MindOutcome.TRUNCATED: SessionEnd.TRUNCATED,
    MindOutcome.FAILED: SessionEnd.FAILED,
}

export_at_zero(
    resident_sessions_total,
    trigger=(one.value for one in WakeTrigger),
    end=(one.value for one in SessionEnd),
)


class _Session:
    """One session while it runs."""

    def __init__(self, claim: Claimed) -> None:
        """Hold a claimed session; nothing is read before :meth:`live`.

        Args:
            claim: The claim the sweep made.
        """
        self._claim = claim
        self._facts: WakeFacts | None = None
        self._context: SessionContext | None = None
        self._refused_for = SessionEnd.STOPPED
        self._marked = False
        self._started = time.monotonic()

    async def live(self) -> SessionEnd:
        """Read the wake, run the loop, and say how it ended.

        Returns:
            How the session ended. A defect is an end too: the claim is given back.
        """
        claim = self._claim
        try:
            facts = await read_wake_facts(claim.user_id, claim.trigger, datetime.now(UTC))
            self._facts = facts
            self._context = SessionContext.at_wake(claim.user_id, claim.session_id, facts)
            # What the application names on its behalf (an untitled discussion) is in the
            # account's language: nobody declares one out of a request (ADR-323).
            with language_scope(facts.language):
                reading = await get_resident_gateway().think(self._run(facts, self._context))
            if reading.replies:
                await self._mark_read()
            return self._ending_of(reading)
        except NoAccountToWakeError:
            # The account left between the claim and its first read: nothing to live in.
            return SessionEnd.STOPPED
        except Exception as broken:  # noqa: BLE001 — said as a failure, the claim given back
            logger.exception(
                "resident_session_broke",
                user_id=str(claim.user_id),
                session_id=str(claim.session_id),
                error_type=type(broken).__name__,
            )
            return SessionEnd.FAILED

    def _run(self, facts: WakeFacts, context: SessionContext) -> MindRun:
        """What the loop is handed."""
        claim = self._claim
        return MindRun(
            user_id=claim.user_id,
            session_id=claim.session_id,
            run_id=claim.run_id,
            charter_values=charter_values(),
            opening=render_wake_packet(facts),
            gestures=build_gestures(context),
            max_steps=settings.resident_max_steps_per_session,
            may_go_on=self.may_go_on,
        )

    def _ending_of(self, reading: MindReading) -> SessionEnd:
        """What the end of the loop means."""
        if reading.outcome is MindOutcome.STOPPED:
            return self._refused_for
        return _ENDINGS[reading.outcome]

    async def may_go_on(self) -> bool:
        """Whether its model may be asked for one more reply: asked before each.

        Returns:
            False once it rests, or when something ended the session; why is kept, and
            the session's step is counted only when a reply is asked for.
        """
        context = self._context
        assert context is not None, "the loop runs inside a session that read its wake"
        if context.counters.steps:
            # Asked again: a reply came back, so its wake was read.
            await self._mark_read()
        if context.rest is not None:
            return False
        refused = await self._why_not()
        if refused is not None:
            self._refused_for = refused
            return False
        context.counters.steps += 1
        return True

    async def _why_not(self) -> SessionEnd | None:
        """What ends the session now, or None while nothing does."""
        if not await is_capability_enabled(PlatformCapability.RESIDENT):
            return SessionEnd.STOPPED
        async with get_db_context() as db:
            may_run = await ResidentRepository(db).may_go_on(self._claim)
        if not may_run:
            return SessionEnd.STOPPED
        verdict = await UsageLimitService.check_user_allowed(self._claim.user_id)
        return None if verdict.allowed else SessionEnd.QUOTA_BLOCKED

    async def _mark_read(self) -> None:
        """Record, once, that what its wake packet counted was read."""
        if self._marked or self._facts is None:
            return
        async with get_db_context() as db:
            await mark_read(db, self._claim.user_id, self._facts.arrivals, self._facts.now)
        self._marked = True

    async def close(self, ending: SessionEnd) -> SessionEnd:
        """Give the claim back and write what became of the session. Never raises.

        Args:
            ending: How it ended, as far as its caller knows.

        Returns:
            How it ended: ``RESTED`` whenever it asked for a rest, whatever came after.
        """
        claim, context = self._claim, self._context
        counters = context.counters if context is not None else SessionCounters()
        rest = context.rest if context is not None else None
        if rest is not None:
            ending = SessionEnd.RESTED
        # Counted before it is written: it ended, whatever the database can be told.
        resident_sessions_total.labels(trigger=claim.trigger.value, end=ending.value).inc()
        resident_session_duration_seconds.observe(time.monotonic() - self._started)
        report = SessionReport(
            ending,
            steps=counters.steps,
            turns=counters.turns,
            cards=counters.cards,
            rest_asked_seconds=rest.asked_seconds if rest is not None else None,
            rest_line=rest.line if rest is not None else None,
        )
        facts = {"user_id": str(claim.user_id), "session_id": str(claim.session_id)}
        try:
            async with get_db_context() as db:
                released = await ResidentRepository(db).release(
                    claim, report, now=datetime.now(UTC)
                )
        except Exception as unwritten:  # noqa: BLE001 — freed later, by the sweep
            logger.error(
                "resident_session_not_closed", error_type=type(unwritten).__name__, **facts
            )
            return ending
        logger.info(
            "resident_session_ended",
            trigger=claim.trigger.value,
            ending=ending.value,
            steps=report.steps,
            turns=report.turns,
            cards=report.cards,
            released=released,
            **facts,
        )
        return ending


async def run_session(claim: Claimed) -> SessionEnd:
    """Live one claimed session, and give its claim back whatever ends it.

    Args:
        claim: The claim the sweep made.

    Returns:
        How the session ended.

    Raises:
        asyncio.CancelledError: The worker stops: the session was closed first.
    """
    session = _Session(claim)
    ending = SessionEnd.ABANDONED
    try:
        ending = await session.live()
    finally:
        ending = await finish_owned_task(
            asyncio.create_task(session.close(ending), name=f"resident_close_{claim.session_id}")
        )
    return ending


__all__ = ["run_session"]

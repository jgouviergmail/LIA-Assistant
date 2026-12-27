"""Durable one-use proposal attempts; a lost import acknowledgement never buys another click."""

import asyncio
import uuid
from contextlib import suppress
from dataclasses import dataclass, replace
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.skills.import_commit import SkillImportCompletionUnknown
from src.domains.skills.import_hooks import AfterSkillCommit, BeforeSkillSwap
from src.domains.skills.import_service import SkillImportService
from src.domains.skills.models import Skill
from src.domains.skills.proposal_errors import (
    COMPLETION_UNKNOWN,
    STALE,
    UNAVAILABLE,
    ProposalRefusal,
)
from src.domains.skills.proposals import ProposalStore, SkillProposal
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ProposalAttempt:
    store: ProposalStore
    original: SkillProposal
    attempted: SkillProposal
    committed: bool = False

    async def settle(self, changed: SkillProposal) -> None:
        try:
            await self.store.transition(self.attempted, changed)
        except Exception as error:
            # The pre-effect installing marker survives; the next click refuses.
            logger.warning("skill_proposal_settlement_pending", error_type=type(error).__name__)


async def begin_proposal_attempt(store: ProposalStore, proposal: SkillProposal) -> ProposalAttempt:
    attempted = replace(proposal, status="installing", attempt_id=uuid.uuid4().hex)
    try:
        accepted = await store.transition(proposal, attempted)
    except Exception as error:
        raise ProposalRefusal(UNAVAILABLE) from error
    if not accepted:
        raise ProposalRefusal(STALE)
    return ProposalAttempt(store, proposal, attempted)


async def end_transaction(db: AsyncSession) -> None:
    """End what the import left open on its session, before the cache is called (ADR-304).

    An import whose commit was not acknowledged leaves its transaction open on
    the caller's session: what it read and, once it started, the account's row,
    which it locks before its last checks and the swap. The door still owes the
    cache its calls — the attempt settled, the claim released — and none of
    them may wait inside a transaction, so it is rolled back first. Nothing is
    lost: what was never committed ends here instead of with the caller's
    session, and a commit the server received is already decided. A session
    with no transaction is left as it is.

    Args:
        db: The session the import ran on.
    """
    # A rollback the database cannot answer has nothing left to undo: the
    # server ends the transaction with the connection.
    with suppress(SQLAlchemyError, OSError, TimeoutError):
        await db.rollback()


async def _end_then_settle(
    db: AsyncSession, attempt: ProposalAttempt, changed: SkillProposal
) -> None:
    """Settle an attempt whose commit was not acknowledged, once its transaction is over.

    The proposal is settled whatever becomes of that rollback: left
    ``installing``, a refused one could never be asked again.

    Args:
        db: The session the import ran on.
        attempt: The claimed attempt.
        changed: The proposal as it stands from now on.
    """
    try:
        await end_transaction(db)
    finally:
        await attempt.settle(changed)


async def execute_proposal_attempt(
    service: SkillImportService,
    attempt: ProposalAttempt,
    *,
    owner_id: UUID,
    before_swap: BeforeSkillSwap,
    before_commit: BeforeSkillSwap,
    after_commit: AfterSkillCommit | None = None,
) -> SkillProposal:
    """Run one claimed attempt through the import pipeline and settle the proposal from it.

    An attempt that committed nothing gives the proposal back to ``pending``:
    it can be asked again. The import's transaction is over before the
    proposal is settled, whichever way the attempt ends.

    Args:
        service: The import pipeline, on the caller's session.
        attempt: The attempt ``begin_proposal_attempt`` claimed.
        owner_id: The account the skill is for.
        before_swap: Checked once more before the files are swapped in.
        before_commit: Checked once more before the commit.
        after_commit: Told, with the registered skill, the moment the commit
            is acknowledged — what lets a caller say « committed » even when
            something after the commit fails.

    Returns:
        The installed proposal.

    Raises:
        ProposalRefusal: ``completion_unknown`` — the commit's acknowledgement
            was lost: the proposal is settled ``unknown`` and never replayed.
    """

    def committed(skill: Skill) -> None:
        attempt.committed = True
        if after_commit is not None:
            after_commit(skill)

    cache_pending = False
    try:
        await service.import_files(
            attempt.original.files,
            owner_id=owner_id,
            before_swap=before_swap,
            before_commit=before_commit,
            after_commit=committed,
        )
        attempt.committed = True
    except SkillImportCompletionUnknown as error:
        await _end_then_settle(service.db, attempt, replace(attempt.attempted, status="unknown"))
        raise ProposalRefusal(COMPLETION_UNKNOWN) from error
    except (Exception, asyncio.CancelledError) as error:
        if not attempt.committed:
            await _end_then_settle(service.db, attempt, attempt.original)
            raise
        cache_pending = True
        logger.warning("skill_proposal_cache_refresh_pending", error_type=type(error).__name__)
        if isinstance(error, asyncio.CancelledError):
            await attempt.settle(replace(attempt.attempted.installed(), cache_refresh_pending=True))
            raise
    installed = replace(attempt.attempted.installed(), cache_refresh_pending=cache_pending)
    await attempt.settle(installed)
    return installed

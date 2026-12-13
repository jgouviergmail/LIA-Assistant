"""Native account cleanup composition; users imports no agents or attachments domain.

An account's erasure waits for every file effect on the account to end: an upload still
being written, a writer of its directory, a RAG path being written or removed. A worker
killed outright ends none of them, and the erasure was held back until an operator ran
``scripts/data/recover_file_writes``. Each such claim records whether the server saw its
boot holding its liveness lock when it was made; once that lock is free, the server has
attested the boot's session gone (ADR-378 amendment 2026-12-04). The erasure then frees
what dead boots left of the account with the operator's own transitions, for the dead
boots alone, in one transaction of its own (:func:`release_dead_file_work`): an upload
becomes a failed one the cleanup removes, a writer is released, a RAG path is retired —
kept when its document was published. No disk work happens there; the erasure's purge
removes what the dead writers left.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.constants import CONVERSATION_CLEANUP_PAGE_SIZE
from src.core.orphan_work import OrphanWork
from src.domains.agents.context.store import get_tool_context_store
from src.domains.attachments.file_cleanup import cleanup_files
from src.domains.attachments.file_repository import AttachmentFileRepository
from src.domains.attachments.models import Attachment
from src.domains.conversations.cleanup_contracts import CleanupState
from src.domains.conversations.cleanup_models import ConversationOperation
from src.domains.conversations.cleanup_port import runtime_cleanup
from src.domains.conversations.cleanup_runner import ConversationCleanupRunner
from src.domains.rag_spaces.file_repository import RAGFileRepository
from src.domains.user_mcp.platform_erasure import erase_platform_accounts
from src.domains.users.file_writers import attested_writer_boots, release_dead_file_writers
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)
from src.infrastructure.streaming.live_orphans import release_dead_live_work
from src.infrastructure.streaming.orphan_recovery import recover_orphaned_execution


class NativeAccountCleanup:
    """Reuse the same durable claims and file remover as targeted retirement."""

    async def release_orphan_work(self, owner: UUID) -> None:
        """Free the account's turn, Live session and file effects dead workers left.

        Each in a transaction of its own, before the erasure takes any lock (ADR-378
        amendment 2026-12-04); each a no-op unless PostgreSQL attests a worker gone.
        """
        await recover_orphaned_execution(owner)
        await release_dead_live_work(owner)
        await release_dead_file_work(owner)

    async def erase_platform_accounts(self, owner: UUID) -> None:
        """What LIA created at each managed platform for the person, erased at the vendor."""
        await erase_platform_accounts(owner)

    async def cleanup_page(self, sessions: async_sessionmaker[AsyncSession], owner: UUID) -> int:
        """Attempt a bounded page; scheduling, not this request, owns eventual retries."""
        async with sessions() as db:
            operation_ids = list(
                await db.scalars(
                    select(ConversationOperation.id)
                    .where(
                        ConversationOperation.user_id == owner,
                        ConversationOperation.state != CleanupState.SUCCEEDED,
                    )
                    .order_by(ConversationOperation.created_at, ConversationOperation.id)
                    .limit(settings.conversation_cleanup_batch_size)
                )
            )
            file_ids = list(
                await db.scalars(
                    select(Attachment.id)
                    .where(
                        Attachment.user_id == owner,
                    )
                    .order_by(Attachment.id)
                    .limit(settings.attachments_cleanup_batch_size)
                )
            )
            await db.commit()
        runner = ConversationCleanupRunner(sessions, runtime_cleanup())
        for operation_id in operation_ids:
            await runner.run_one(operation_id=operation_id)
        async with sessions() as db:
            removed = await cleanup_files(db, ids=file_ids)
        return removed["deleted"]

    async def purge_store(self, owner: UUID) -> int:
        """The native API covers the root, children and vector rows without SQL guessing."""
        store = await get_tool_context_store()
        count = 0
        while page := await store.asearch((str(owner),), limit=CONVERSATION_CLEANUP_PAGE_SIZE):
            for item in page:
                await store.adelete(item.namespace, item.key)
                count += 1
        return count


async def release_dead_file_work(owner: UUID) -> int:
    """Free the account's file effects dead workers left unfinished, for its erasure.

    Never raises anything but a cancellation: what cannot be freed stays as the erasure
    found it, and the erasure reports itself pending, as it always did.

    Args:
        owner: The account being erased.

    Returns:
        How many uploads, writers and RAG paths were freed.
    """
    return await recover_or_leave(
        OrphanWork.FILE_WRITES, lambda: _release_dead_files(owner), user_id=str(owner)
    )


async def _release_dead_files(owner: UUID) -> int:
    """Read the boots holding the account's file effects; free the dead ones' in one go."""
    async with get_db_context() as db:
        uploads = AttachmentFileRepository(db)
        paths = RAGFileRepository(db)
        boots = (
            await uploads.attested_upload_boots(owner)
            | await attested_writer_boots(db, owner)
            | await paths.attested_effect_boots(owner=owner)
        )
        dead = await dead_boots(db, boots)
        if not dead:
            return 0
        freed = (
            await uploads.retire_dead_uploads(owner, dead)
            + await release_dead_file_writers(db, owner, dead)
            + await paths.retire_dead_effects(dead, owner=owner)
        )
    note_orphan_work_recovered(
        OrphanWork.FILE_WRITES,
        count=freed,
        user_id=str(owner),
        worker_ids=",".join(sorted(str(boot) for boot in dead)),
    )
    return freed

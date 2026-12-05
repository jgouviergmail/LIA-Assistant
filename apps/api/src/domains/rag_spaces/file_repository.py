"""Atomic RAG file ownership; every method is SQL-only and leaves commit to its caller."""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, exists, func, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from src.core.constants import RAG_FILE_SPACE_LOCK_SCOPE
from src.core.repository import BaseRepository
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.rag_spaces.file_models import RAGFileIntent, RAGFileKind, RAGFileStatus
from src.domains.rag_spaces.models import RAGDocument, RAGSpace
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.database.worker_liveness import boot_holds_its_lock


class RAGFileOwnershipLost(RuntimeError):
    """The exact writer/remover no longer owns this path; no further effect is allowed."""


@dataclass(frozen=True, slots=True)
class RAGFileTicket:
    """An immutable path and unique owner, passed through publication or cleanup."""

    id: UUID
    user_id: UUID
    space_id: UUID
    filename: str
    worker_id: UUID
    owner_token: UUID
    identity_digest: str | None = None
    allow_unobserved: bool = False
    kind: RAGFileKind = RAGFileKind.FILE


def _published() -> ColumnElement[bool]:
    """Published rows keep their files or tree, whatever their processing status."""
    return or_(
        and_(
            RAGFileIntent.kind == RAGFileKind.FILE,
            exists().where(
                RAGDocument.user_id == RAGFileIntent.user_id,
                RAGDocument.space_id == RAGFileIntent.space_id,
                RAGDocument.filename == RAGFileIntent.filename,
            ),
        ),
        and_(
            RAGFileIntent.kind == RAGFileKind.SPACE,
            exists().where(
                RAGSpace.user_id == RAGFileIntent.user_id,
                RAGSpace.id == RAGFileIntent.space_id,
            ),
        ),
    )


def _tree_idle() -> ColumnElement[bool]:
    """A tree is never removed while an exact writer or remover still owns a child."""
    child = aliased(RAGFileIntent)
    return or_(
        RAGFileIntent.kind == RAGFileKind.FILE,
        ~exists().where(
            child.user_id == RAGFileIntent.user_id,
            child.space_id == RAGFileIntent.space_id,
            child.kind == RAGFileKind.FILE,
            child.status.in_((RAGFileStatus.WRITING, RAGFileStatus.REMOVING)),
        ),
    )


def _owned(ticket: RAGFileTicket, status: RAGFileStatus) -> tuple[ColumnElement[bool], ...]:
    return (
        RAGFileIntent.id == ticket.id,
        RAGFileIntent.user_id == ticket.user_id,
        RAGFileIntent.space_id == ticket.space_id,
        RAGFileIntent.filename == ticket.filename,
        RAGFileIntent.kind == ticket.kind,
        RAGFileIntent.worker_id == ticket.worker_id,
        RAGFileIntent.owner_token == ticket.owner_token,
        RAGFileIntent.status == status,
    )


class RAGFileRepository(BaseRepository[RAGFileIntent]):
    """Keep candidates and retirements durable without holding SQL locks around disk I/O."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGFileIntent)

    async def reserve(self, user_id: UUID, space_id: UUID, filename: str) -> RAGFileTicket:
        """Reserve an exclusive, server-minted filename before any bytes are written."""
        if not filename or filename in {".", ".."} or any(c in filename for c in "/\\:"):
            raise ValueError("A file intent requires a literal stored filename")
        await hold_owner_lock(self.db, RAG_FILE_SPACE_LOCK_SCOPE, space_id)
        if await self.db.scalar(
            select(RAGFileIntent.id).where(
                RAGFileIntent.user_id == user_id,
                RAGFileIntent.space_id == space_id,
                RAGFileIntent.kind == RAGFileKind.SPACE,
            )
        ):
            raise RAGFileOwnershipLost("The space's tree is already retired")
        ticket = RAGFileTicket(uuid4(), user_id, space_id, filename, WORKER_BOOT_ID, uuid4())
        self.db.add(
            RAGFileIntent(
                id=ticket.id,
                user_id=user_id,
                space_id=space_id,
                filename=filename,
                status=RAGFileStatus.WRITING,
                worker_id=ticket.worker_id,
                owner_token=ticket.owner_token,
                allow_unobserved=True,
                # The server attests, in this very transaction, that this boot holds its
                # liveness lock: only then is the path retired once the boot is gone.
                liveness_attested=await boot_holds_its_lock(self.db, WORKER_BOOT_ID),
            )
        )
        await self.db.flush()
        return ticket

    async def retire_space(self, user_id: UUID, space_id: UUID) -> UUID:
        """Fence new candidates and retain the whole tree in its parent's deletion commit."""
        await hold_owner_lock(self.db, RAG_FILE_SPACE_LOCK_SCOPE, space_id)
        intent = RAGFileIntent(
            user_id=user_id,
            space_id=space_id,
            filename="",
            kind=RAGFileKind.SPACE,
            status=RAGFileStatus.RETIRED,
            allow_unobserved=False,
        )
        self.db.add(intent)
        await self.db.flush()
        return intent.id

    async def observe(self, ticket: RAGFileTicket, digest: str) -> None:
        """Record only this writer's joined file identity, without publishing it."""
        identity = await self.db.scalar(
            update(RAGFileIntent)
            .where(*_owned(ticket, RAGFileStatus.WRITING))
            .values(identity_digest=digest)
            .returning(RAGFileIntent.id)
        )
        if identity is None:
            raise RAGFileOwnershipLost()

    async def lock_writer(self, ticket: RAGFileTicket) -> bool:
        """Fence processor admission against retirement of this exact candidate."""
        identity = await self.db.scalar(
            select(RAGFileIntent.id).where(*_owned(ticket, RAGFileStatus.WRITING)).with_for_update()
        )
        return identity is not None

    async def require_observed_removal(self, ticket: RAGFileTicket) -> None:
        """A joined writer that found a replaced inode must never authorize blind removal."""
        identity = await self.db.scalar(
            update(RAGFileIntent)
            .where(*_owned(ticket, RAGFileStatus.WRITING))
            .values(allow_unobserved=False)
            .returning(RAGFileIntent.id)
        )
        if identity is None:
            raise RAGFileOwnershipLost()

    async def publish(self, ticket: RAGFileTicket) -> None:
        """Consume the candidate in the same transaction that publishes its document."""
        identity = await self.db.scalar(
            delete(RAGFileIntent)
            .where(*_owned(ticket, RAGFileStatus.WRITING))
            .returning(RAGFileIntent.id)
        )
        if identity is None:
            raise RAGFileOwnershipLost()

    async def abandon(self, ticket: RAGFileTicket) -> None:
        """After joined failure, retire only an unpublished candidate still owned by its writer."""
        await self.db.execute(
            update(RAGFileIntent)
            .where(*_owned(ticket, RAGFileStatus.WRITING), ~_published())
            .values(status=RAGFileStatus.RETIRED, worker_id=None, owner_token=None)
        )

    async def retire(
        self, user_id: UUID, space_id: UUID, filename: str, digest: str | None
    ) -> UUID:
        """Retain the observed old path in the transaction deleting or replacing its row."""
        identity = await self.db.scalar(
            pg_insert(RAGFileIntent)
            .values(
                id=uuid4(),
                user_id=user_id,
                space_id=space_id,
                filename=filename,
                status=RAGFileStatus.RETIRED,
                identity_digest=digest,
                worker_id=None,
                owner_token=None,
                allow_unobserved=False,
            )
            .on_conflict_do_nothing(constraint="uq_rag_file_intent_path")
            .returning(RAGFileIntent.id)
        )
        if identity is not None:
            return identity
        current = await self.db.scalar(
            select(RAGFileIntent)
            .where(
                RAGFileIntent.user_id == user_id,
                RAGFileIntent.space_id == space_id,
                RAGFileIntent.filename == filename,
            )
            .with_for_update()
        )
        if (
            current is None
            or current.status != RAGFileStatus.RETIRED
            or current.identity_digest != digest
            or current.allow_unobserved
        ):
            raise RAGFileOwnershipLost("The old path already has a different unfinished effect")
        return current.id

    async def retire_batch(
        self, user_id: UUID, space_id: UUID, files: Collection[tuple[str, str | None]]
    ) -> tuple[UUID, ...]:
        """Stage a bounded exact batch in one SQL statement; a conflicting path refuses it."""
        values = [
            {
                "id": uuid4(),
                "user_id": user_id,
                "space_id": space_id,
                "filename": filename,
                "status": RAGFileStatus.RETIRED,
                "identity_digest": digest,
                "worker_id": None,
                "owner_token": None,
                "allow_unobserved": False,
            }
            for filename, digest in files
        ]
        if not values:
            return ()
        return tuple(
            await self.db.scalars(
                pg_insert(RAGFileIntent).values(values).returning(RAGFileIntent.id)
            )
        )

    async def claim_removal(
        self, *, excluding: Collection[UUID] = (), only_ids: Collection[UUID] | None = None
    ) -> RAGFileTicket | None:
        """Claim one retired path; neither another worker nor age can steal a live removal."""
        statement = (
            select(RAGFileIntent)
            .where(
                RAGFileIntent.status == RAGFileStatus.RETIRED,
                ~_published(),
                _tree_idle(),
                RAGFileIntent.id.not_in(excluding),
            )
            .order_by(RAGFileIntent.created_at, RAGFileIntent.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if only_ids is not None:
            statement = statement.where(RAGFileIntent.id.in_(only_ids))
        row = await self.db.scalar(statement)
        if row is None:
            return None
        row.status, row.worker_id, row.owner_token = RAGFileStatus.REMOVING, WORKER_BOOT_ID, uuid4()
        row.liveness_attested = await boot_holds_its_lock(self.db, WORKER_BOOT_ID)
        return RAGFileTicket(
            row.id,
            row.user_id,
            row.space_id,
            row.filename,
            row.worker_id,
            row.owner_token,
            row.identity_digest,
            row.allow_unobserved,
            RAGFileKind(row.kind),
        )

    async def settle_removal(self, ticket: RAGFileTicket, *, removed: bool) -> bool:
        """Only the current remover closes or releases its own physical result."""
        condition = _owned(ticket, RAGFileStatus.REMOVING)
        if removed:
            identity = await self.db.scalar(
                delete(RAGFileIntent).where(*condition).returning(RAGFileIntent.id)
            )
        else:
            identity = await self.db.scalar(
                update(RAGFileIntent)
                .where(*condition)
                .values(status=RAGFileStatus.RETIRED, worker_id=None, owner_token=None)
                .returning(RAGFileIntent.id)
            )
        return identity is not None

    async def count_worker(self, worker_id: UUID) -> int:
        """Exact number of unresolved file effects held by the named boot."""
        count = await self.db.scalar(
            select(func.count())
            .select_from(RAGFileIntent)
            .where(RAGFileIntent.worker_id == worker_id)
        )
        return int(count or 0)

    async def has_pending(self, identities: Collection[UUID] | None = None) -> bool:
        """A cleanup result is complete only when its exact durable effects are closed."""
        statement = select(RAGFileIntent.id)
        if identities is not None:
            statement = statement.where(RAGFileIntent.id.in_(identities))
        return await self.db.scalar(statement.limit(1)) is not None

    async def retire_stopped_worker(self, worker_id: UUID) -> int:
        """Operator-only recovery after this exact process and every child are proven stopped."""
        return await self._retire_owned(RAGFileIntent.worker_id == worker_id)

    async def attested_effect_boots(
        self, *, owner: UUID | None = None, only_ids: Collection[UUID] | None = None
    ) -> set[UUID]:
        """The other boots whose attested writes or removals are unfinished, in scope.

        In scope: the account's paths for its erasure; for a cleanup of exact intents,
        every path of their spaces — a tree is removed only once each child is idle; for
        the maintenance sweep, every path.
        """
        return set(
            await self.db.scalars(
                select(RAGFileIntent.worker_id)
                .where(
                    RAGFileIntent.status.in_((RAGFileStatus.WRITING, RAGFileStatus.REMOVING)),
                    RAGFileIntent.liveness_attested.is_(True),
                    RAGFileIntent.worker_id.is_not(None),
                    RAGFileIntent.worker_id != WORKER_BOOT_ID,
                    *await self._scope(owner, only_ids),
                )
                .distinct()
            )
        )

    async def retire_dead_effects(
        self,
        dead: Collection[UUID],
        *,
        owner: UUID | None = None,
        only_ids: Collection[UUID] | None = None,
    ) -> int:
        """Retire, in scope, the attested writes and removals of boots the server attests gone.

        The operator's transition (:meth:`retire_stopped_worker`), attested by the server
        instead (``worker_liveness.dead_boots``, ADR-378 amendment 2026-12-04): a
        published path is kept, an unpublished one is retired for the cleanup to remove.
        A boot that outlived its session finds its path's ownership lost.
        """
        return await self._retire_owned(
            RAGFileIntent.worker_id.in_(dead),
            RAGFileIntent.liveness_attested.is_(True),
            *await self._scope(owner, only_ids),
        )

    async def _scope(
        self, owner: UUID | None, only_ids: Collection[UUID] | None
    ) -> tuple[ColumnElement[bool], ...]:
        """The paths a recovery may touch: an account's, the spaces of exact intents, or all.

        The spaces are read once, before any statement may remove an intent naming them.
        """
        if owner is not None:
            return (RAGFileIntent.user_id == owner,)
        if only_ids is None:
            return ()
        spaces = (
            await self.db.execute(
                select(RAGFileIntent.user_id, RAGFileIntent.space_id)
                .where(RAGFileIntent.id.in_(only_ids))
                .distinct()
            )
        ).all()
        return (
            tuple_(RAGFileIntent.user_id, RAGFileIntent.space_id).in_(
                [(row.user_id, row.space_id) for row in spaces]
            ),
        )

    async def _retire_owned(self, *where: ColumnElement[bool]) -> int:
        """Drop a published path's intent, retire an unpublished one: neither has an owner."""
        # A canonical file stays kept even if an earlier caller lost its commit answer.
        await self.db.execute(delete(RAGFileIntent).where(*where, _published()))
        identities = list(
            await self.db.scalars(
                update(RAGFileIntent)
                .where(*where, ~_published())
                .values(status=RAGFileStatus.RETIRED, worker_id=None, owner_token=None)
                .returning(RAGFileIntent.id)
            )
        )
        return len(identities)

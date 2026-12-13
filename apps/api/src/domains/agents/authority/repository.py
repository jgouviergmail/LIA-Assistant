"""The person's grants, read and written in ONE place (ADR-418)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, or_, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.agents.authority.acts import Act, Target, TargetKind
from src.domains.agents.authority.models import ActAuthorization, ActMessageWaiver

#: The partial index that holds one active grant per (account, act, target).
_ACTIVE_GRANT = text("revoked_at IS NULL")
_ACTIVE_GRANT_COLUMNS = ("user_id", "act", "target_kind", "target")


class ActAuthorizationRepository(BaseRepository[ActAuthorization]):
    """Grants of one account at a time; every statement names the account."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to a session.

        Args:
            db: The caller's session.
        """
        super().__init__(db, ActAuthorization)

    async def list_active(self, user_id: UUID) -> list[ActAuthorization]:
        """The account's grants that hold, by act then target, ending on the identifier.

        Args:
            user_id: The account.

        Returns:
            The active grants.
        """
        result = await self.db.execute(
            select(ActAuthorization)
            .where(ActAuthorization.user_id == user_id, ActAuthorization.revoked_at.is_(None))
            .order_by(
                ActAuthorization.act,
                ActAuthorization.target_kind,
                ActAuthorization.target,
                ActAuthorization.id,
            )
        )
        return list(result.scalars().all())

    async def grant(
        self, user_id: UUID, act: Act, targets: Sequence[Target], *, granted_from: str
    ) -> list[ActAuthorization]:
        """Grant the act toward each target; a target already granted keeps its grant.

        One statement inserts what is missing (the active-grant index absorbs a grant that
        already holds, a concurrent one included), a second reads them all back.

        Args:
            user_id: The account.
            act: The act.
            targets: The targets, each normalised by ``authority/acts``.
            granted_from: ``card`` or ``settings``.

        Returns:
            The active grant of each target, in the list's stable order.
        """
        if not targets:
            return []
        now = datetime.now(UTC)
        await self.db.execute(
            pg_insert(ActAuthorization)
            .values(
                [
                    {
                        "user_id": user_id,
                        "act": act.value,
                        "target_kind": target.kind.value,
                        "target": target.key,
                        "granted_from": granted_from,
                        "created_at": now,
                        "updated_at": now,
                    }
                    for target in targets
                ]
            )
            .on_conflict_do_nothing(
                index_elements=list(_ACTIVE_GRANT_COLUMNS), index_where=_ACTIVE_GRANT
            )
        )
        pairs = [(target.kind.value, target.key) for target in targets]
        result = await self.db.execute(
            select(ActAuthorization)
            .where(
                ActAuthorization.user_id == user_id,
                ActAuthorization.act == act.value,
                ActAuthorization.revoked_at.is_(None),
                tuple_(ActAuthorization.target_kind, ActAuthorization.target).in_(pairs),
            )
            .order_by(ActAuthorization.target_kind, ActAuthorization.target, ActAuthorization.id)
        )
        return list(result.scalars().all())

    async def revoke(self, user_id: UUID, grant_id: UUID) -> ActAuthorization | None:
        """Withdraw one of the account's active grants; its row stays, stamped.

        Args:
            user_id: The account, which must own the grant.
            grant_id: The grant.

        Returns:
            The revoked grant, or None when the account holds no such active grant.
        """
        now = datetime.now(UTC)
        result = await self.db.execute(
            update(ActAuthorization)
            .where(
                ActAuthorization.id == grant_id,
                ActAuthorization.user_id == user_id,
                ActAuthorization.revoked_at.is_(None),
            )
            .values(revoked_at=now, updated_at=now)
            .returning(ActAuthorization)
            .execution_options(synchronize_session="fetch")
        )
        return result.scalars().one_or_none()

    async def holds_any_of(self, user_id: UUID, acts: Iterable[Act]) -> bool:
        """Whether the account holds an active grant of one of these acts.

        One indexed read, made before a routine lets a tool build a draft: an account
        holding no grant of what the tool builds builds nothing.

        Args:
            user_id: The account.
            acts: The acts the tool may build.

        Returns:
            True when one active grant names one of the acts.
        """
        names = [act.value for act in acts]
        if not names:
            return False
        result = await self.db.execute(
            select(ActAuthorization.id)
            .where(
                ActAuthorization.user_id == user_id,
                ActAuthorization.act.in_(names),
                ActAuthorization.revoked_at.is_(None),
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def held_at(
        self, user_id: UUID, act: Act, targets: Sequence[Target], at: datetime
    ) -> frozenset[Target]:
        """The targets a grant of this act held at one instant.

        A draft is judged at the instant it was built: a grant created after it, or
        revoked before it, does not answer for it — so a grant typed while a card waits
        never overrides the person's answer to that card.

        Args:
            user_id: The account.
            act: The act.
            targets: The targets to look for.
            at: The instant, timezone-aware.

        Returns:
            The subset of ``targets`` that held a grant at ``at``.
        """
        if not targets:
            return frozenset()
        pairs = [(target.kind.value, target.key) for target in targets]
        result = await self.db.execute(
            select(ActAuthorization.target_kind, ActAuthorization.target).where(
                ActAuthorization.user_id == user_id,
                ActAuthorization.act == act.value,
                tuple_(ActAuthorization.target_kind, ActAuthorization.target).in_(pairs),
                ActAuthorization.created_at <= at,
                or_(
                    ActAuthorization.revoked_at.is_(None),
                    and_(
                        ActAuthorization.revoked_at.is_not(None), ActAuthorization.revoked_at > at
                    ),
                ),
            )
        )
        return frozenset(Target(TargetKind(kind), key) for kind, key in result.tuples().all())


class ActMessageWaiverRepository(BaseRepository[ActMessageWaiver]):
    """The words that dispensed one draft from its card (C4); every statement names the account."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to a session.

        Args:
            db: The caller's session.
        """
        super().__init__(db, ActMessageWaiver)

    async def record(self, user_id: UUID, draft_id: str, act: Act, passage: str) -> None:
        """Keep the words that answered this draft; a second answer of it keeps the first.

        Args:
            user_id: The account whose message it was.
            draft_id: The draft the words answered.
            act: Its act.
            passage: The person's words, stored encrypted.
        """
        now = datetime.now(UTC)
        await self.db.execute(
            pg_insert(ActMessageWaiver)
            .values(
                user_id=user_id,
                draft_id=draft_id,
                act=act.value,
                passage_encrypted=encrypt_data(passage),
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "draft_id"])
        )

    async def passages_for(self, user_id: UUID, draft_ids: Iterable[str]) -> dict[str, str]:
        """The words kept for each of these drafts of the account, decrypted.

        Args:
            user_id: The account.
            draft_ids: The drafts a register page shows.

        Returns:
            The words by draft; a draft no message answered is absent.
        """
        wanted = sorted(set(draft_ids))
        if not wanted:
            return {}
        result = await self.db.execute(
            select(ActMessageWaiver.draft_id, ActMessageWaiver.passage_encrypted).where(
                ActMessageWaiver.user_id == user_id, ActMessageWaiver.draft_id.in_(wanted)
            )
        )
        return {draft_id: decrypt_data(words) for draft_id, words in result.tuples().all()}

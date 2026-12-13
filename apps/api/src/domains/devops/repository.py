"""The transitions of an operations run: each one conditional statement.

A run is CLAIMED before the host is asked (``record``), followed by one worker
boot, and closed from the host's verdict (``settle``) — by that follower, or by
whoever took the run over. The follower holds a ``claim_token``: every write of
its own is conditioned on it, so a follower whose run was taken over changes
nothing. A run changes hands in two cases only, never on an age (ADR-378):

- its follower RELEASED it (it stopped waiting; the run goes on, on the host);
- its follower's boot is attested dead by PostgreSQL, and the server had
  attested that boot at the claim (``liveness_attested``).

What the run was asked and what it answered are encrypted here: nothing above
this module handles their stored form.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from src.core.conversation_target import ConversationOrigin
from src.core.repository import BaseRepository
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.devops.models import (
    UNSETTLED_STATUSES,
    DevOpsRun,
    DevOpsRunKind,
    DevOpsRunStatus,
)
from src.infrastructure.database.conversation_origin import origin_columns
from src.infrastructure.database.worker_liveness import boot_holds_its_lock


@dataclass(frozen=True, slots=True)
class RunSettlement:
    """What closes a run.

    Attributes:
        status: The closed state.
        error_code: Why it failed; None for a success.
        session_id: The CLI session the host names; None when it named none (a
            run cut before its last word), and the session the run was started
            in is then kept.
        result: The verdict's content (report, commands, refusals), stored encrypted.
        commands_count: How many commands the run attempted.
        denied_count: How many were refused.
        duration_ms: The run's wall-clock duration on the host.
        cli_version: The CLI that ran.
        model: The model that ran.
    """

    status: DevOpsRunStatus
    error_code: str | None
    session_id: UUID | None = None
    result: dict[str, Any] | None = None
    commands_count: int = 0
    denied_count: int = 0
    duration_ms: int | None = None
    cli_version: str | None = None
    model: str | None = None


class DevOpsRunRepository(BaseRepository[DevOpsRun]):
    """Operations runs. Every method is one step of a transaction its caller owns."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to a session.

        Args:
            db: The caller's session.
        """
        super().__init__(db, DevOpsRun)

    async def record(
        self,
        *,
        run_id: UUID,
        user_id: UUID,
        origin: ConversationOrigin | None,
        server: str,
        kind: DevOpsRunKind,
        task: str,
        session_id: UUID | None,
    ) -> UUID:
        """Claim a run before the host is asked to start it.

        Args:
            run_id: The run's id, the one the host will know it by.
            user_id: The administrator who asked.
            origin: The discussion generation it was asked from; None outside any.
            server: The server's name.
            kind: What the run is for.
            task: What was asked, stored encrypted.
            session_id: The CLI session the run is started in — a new one or one
                it resumes: known before the host is asked, so a run that never
                reports can still be resumed.

        Returns:
            The follower's claim token.

        Raises:
            IntegrityError: A run of this id was already recorded.
        """
        token = uuid4()
        self.db.add(
            DevOpsRun(
                id=run_id,
                user_id=user_id,
                **origin_columns(origin),
                server=server,
                kind=kind.value,
                status=DevOpsRunStatus.STARTING.value,
                session_id=session_id,
                task_encrypted=encrypt_data(task),
                follower_boot_id=WORKER_BOOT_ID,
                # The server attests, in this very transaction, that this boot holds its
                # liveness lock: only then is the run taken over once the boot is gone.
                liveness_attested=await boot_holds_its_lock(self.db, WORKER_BOOT_ID),
                claim_token=token,
            )
        )
        await self.db.flush()
        return token

    async def _held(self, run_id: UUID, token: UUID, **values: Any) -> bool:
        """Write on a run this follower still holds and that no verdict closed."""
        written = await self.db.execute(
            update(DevOpsRun)
            .where(
                DevOpsRun.id == run_id,
                DevOpsRun.claim_token == token,
                DevOpsRun.status.in_(UNSETTLED_STATUSES),
            )
            .values(**values)
            .returning(DevOpsRun.id)
        )
        return written.scalar_one_or_none() is not None

    async def mark_running(self, run_id: UUID, token: UUID) -> bool:
        """The host confirmed the start.

        Args:
            run_id: The run.
            token: The follower's claim token.

        Returns:
            Whether the run was this follower's to mark.
        """
        return await self._held(run_id, token, status=DevOpsRunStatus.RUNNING.value)

    async def settle(self, run_id: UUID, token: UUID, settlement: RunSettlement) -> bool:
        """Close a run from its verdict. A run is closed once, by whoever holds it.

        Args:
            run_id: The run.
            token: The follower's claim token.
            settlement: What closes it.

        Returns:
            Whether this call closed the run.
        """
        result = settlement.result
        return await self._held(
            run_id,
            token,
            status=settlement.status.value,
            error_code=settlement.error_code,
            # A verdict that names no session leaves the one the run was started in.
            session_id=func.coalesce(settlement.session_id, DevOpsRun.session_id),
            result_encrypted=None if result is None else encrypt_data(json.dumps(result)),
            commands_count=settlement.commands_count,
            denied_count=settlement.denied_count,
            duration_ms=settlement.duration_ms,
            cli_version=settlement.cli_version,
            model=settlement.model,
            ended_at=func.now(),
            follower_boot_id=None,
            claim_token=None,
        )

    async def release(self, run_id: UUID, token: UUID) -> bool:
        """Stop following a run that goes on: whoever comes next takes it over.

        Args:
            run_id: The run.
            token: The follower's claim token.

        Returns:
            Whether the run was this follower's to release.
        """
        return await self._held(run_id, token, follower_boot_id=None, claim_token=None)

    async def take_over(
        self, run_id: UUID, *, dead: frozenset[UUID], by_operator: bool = False
    ) -> UUID | None:
        """Become the follower of a run nobody follows any more.

        Args:
            run_id: The run.
            dead: The worker boots PostgreSQL attests are gone
                (``worker_liveness.dead_boots``).
            by_operator: The boots of ``dead`` are gone by an OPERATOR's decision,
                which stands in for the attestation the server could not give: a
                claim the server never attested is then taken over too.

        Returns:
            The new claim token, or None when the run is settled, followed by a
            boot that is not in ``dead``, or — unless an operator decided — held
            by a claim the server never attested.
        """
        token = uuid4()
        orphaned: ColumnElement[bool] = DevOpsRun.follower_boot_id.in_(dead)
        if not by_operator:
            orphaned = and_(orphaned, DevOpsRun.liveness_attested.is_(True))
        taken = await self.db.execute(
            update(DevOpsRun)
            .where(
                DevOpsRun.id == run_id,
                DevOpsRun.status.in_(UNSETTLED_STATUSES),
                or_(DevOpsRun.follower_boot_id.is_(None), orphaned),
            )
            .values(
                follower_boot_id=WORKER_BOOT_ID,
                liveness_attested=await boot_holds_its_lock(self.db, WORKER_BOOT_ID),
                claim_token=token,
            )
            .returning(DevOpsRun.id)
        )
        return token if taken.scalar_one_or_none() is not None else None

    async def without_a_living_follower_here(self) -> list[tuple[UUID, UUID | None]]:
        """The unsettled runs this boot does not follow, oldest first.

        Returns:
            Each run with its follower's boot — None for a released run. Whether
            a boot is gone is ``dead_boots``' to say, not this list's.
        """
        rows = await self.db.execute(
            select(DevOpsRun.id, DevOpsRun.follower_boot_id)
            .where(
                DevOpsRun.status.in_(UNSETTLED_STATUSES),
                or_(
                    DevOpsRun.follower_boot_id.is_(None),
                    DevOpsRun.follower_boot_id != WORKER_BOOT_ID,
                ),
            )
            .order_by(DevOpsRun.created_at, DevOpsRun.id)
        )
        return [(run_id, boot) for run_id, boot in rows.all()]

    async def mark_delivered(self, run_id: UUID) -> bool:
        """Record that the run's outcome reached the person. It is told once.

        Args:
            run_id: The run.

        Returns:
            Whether this call is the one that recorded it.
        """
        written = await self.db.execute(
            update(DevOpsRun)
            .where(DevOpsRun.id == run_id, DevOpsRun.delivered_at.is_(None))
            .values(delivered_at=func.now())
            .returning(DevOpsRun.id)
        )
        return written.scalar_one_or_none() is not None

    async def settled_and_undelivered(self) -> list[UUID]:
        """The closed runs whose outcome reached nobody yet, oldest first."""
        rows = await self.db.scalars(
            select(DevOpsRun.id)
            .where(
                DevOpsRun.status.not_in(UNSETTLED_STATUSES),
                DevOpsRun.delivered_at.is_(None),
            )
            .order_by(DevOpsRun.created_at, DevOpsRun.id)
        )
        return list(rows.all())


def task_of(run: DevOpsRun) -> str:
    """What a run was asked, decrypted."""
    return decrypt_data(run.task_encrypted) if run.task_encrypted else ""


def result_of(run: DevOpsRun) -> dict[str, Any]:
    """What a run answered, decrypted; empty while it has no verdict."""
    if not run.result_encrypted:
        return {}
    content = json.loads(decrypt_data(run.result_encrypted))
    return content if isinstance(content, dict) else {}


__all__ = ["DevOpsRunRepository", "RunSettlement", "result_of", "task_of"]

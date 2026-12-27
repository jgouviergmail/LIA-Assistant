"""The administration's acts on a lived-in account (spec 2026-12-22).

An administrator declares an ordinary account lived in by a model, pauses it, resumes it
and wakes it now. An act that changes something writes one line of the admin audit log;
an act that changes nothing writes none. Nothing here reads the notebook or what was said.

A session that is running learns of a pause or of the switch at its next step: it reads
its account's row before each call of its model, and stops.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import (
    ResourceConflictError,
    ResourceNotFoundError,
    raise_invalid_input,
    raise_user_not_found,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.resident.authority import lived_in
from src.domains.resident.models import Resident
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import WakeTrigger
from src.domains.users.models import User
from src.domains.users.repository import UserRepository

logger = structlog.get_logger(__name__)

#: What the audit log names: the lived-in state of an account, by the account's id.
_AUDIT_RESOURCE: Final = "resident"
ACTION_ENABLED: Final = "resident_enabled"
ACTION_DISABLED: Final = "resident_disabled"
ACTION_PAUSED: Final = "resident_paused"
ACTION_RESUMED: Final = "resident_resumed"
ACTION_WOKEN: Final = "resident_woken"


@dataclass(frozen=True, slots=True)
class Actor:
    """The administrator behind an act, as the audit log names them.

    Attributes:
        user_id: The administrator.
        ip_address: Where the request came from.
        user_agent: What sent it.
    """

    user_id: UUID
    ip_address: str | None = None
    user_agent: str | None = None


class ResidentAdminService:
    """Declares an account lived in, pauses it, resumes it, wakes it now."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ResidentRepository(db)
        self._users = UserRepository(db)

    async def set_enabled(self, actor: Actor, user_id: UUID, enabled: bool) -> Resident:
        """Declare an account lived in by a model, or take the declaration back.

        Switching on sets the next wake to now: the first one is the account's birth.
        Switching off keeps the row, the journal and the notebook.

        Args:
            actor: The administrator.
            user_id: The account.
            enabled: The switch.

        Returns:
            The account's row.

        Raises:
            ResourceNotFoundError: The account does not exist or is deleted; or there is
                nothing to switch off.
            ValidationError: The account is an administrator's.
        """
        if not enabled:
            return await self._switch_off(actor, user_id)
        if await self._is_administrator(user_id):
            raise_invalid_input(
                "An administrator account cannot be lived in by a model", user_id=str(user_id)
            )
        now = datetime.now(UTC)
        resident = await self.repository.ensure(user_id, now=now)
        if resident.enabled:
            return resident
        resident.enabled = True
        resident.born_at = resident.born_at or now
        resident.next_wake_at = now
        resident.wake_trigger = _administrators_trigger(resident)
        await self.db.flush()
        await self._record(actor, ACTION_ENABLED, user_id)
        return resident

    async def pause(self, actor: Actor, user_id: UUID, note: str | None) -> Resident:
        """Pause a lived-in account: no session starts, a running one stops at its next step.

        Args:
            actor: The administrator.
            user_id: The account.
            note: Why, in the administrator's own words; kept encrypted, read by
                administrators, and by the account in the archive of its own data.

        Returns:
            The account's row.

        Raises:
            ResourceNotFoundError: The account was never declared lived in.
        """
        resident = await self._declared(user_id)
        words = (note or "").strip() or None
        if resident.paused_at is not None and words == pause_note_of(resident):
            return resident
        resident.paused_at = resident.paused_at or datetime.now(UTC)
        resident.pause_note_encrypted = encrypt_data(words) if words else None
        await self.db.flush()
        await self._record(actor, ACTION_PAUSED, user_id, with_note=bool(words))
        return resident

    async def resume(self, actor: Actor, user_id: UUID) -> Resident:
        """End a pause: the account wakes at the instant it was due, or at once if it passed.

        Args:
            actor: The administrator.
            user_id: The account.

        Returns:
            The account's row.

        Raises:
            ResourceNotFoundError: The account was never declared lived in.
        """
        resident = await self._declared(user_id)
        if resident.paused_at is None:
            return resident
        resident.paused_at = None
        resident.pause_note_encrypted = None
        await self.db.flush()
        await self._record(actor, ACTION_RESUMED, user_id)
        return resident

    async def wake_now(self, actor: Actor, user_id: UUID) -> Resident:
        """Bring the next wake of a lived-in account to now.

        An account already in session is left alone: it is awake.

        Args:
            actor: The administrator.
            user_id: The account.

        Returns:
            The account's row.

        Raises:
            ResourceNotFoundError: The account was never declared lived in.
            ResourceConflictError: The account may not run: paused, switched off, or no
                longer an ordinary active account.
        """
        resident = await self._declared(user_id)
        if resident.paused_at is not None:
            raise ResourceConflictError(_AUDIT_RESOURCE, detail="The account is paused")
        if not await lived_in(self.db, user_id):
            raise ResourceConflictError(
                _AUDIT_RESOURCE, detail="The account is not lived in by a model"
            )
        if resident.claim_token is not None:
            return resident
        resident.next_wake_at = datetime.now(UTC)
        resident.wake_trigger = _administrators_trigger(resident)
        await self.db.flush()
        await self._record(actor, ACTION_WOKEN, user_id)
        return resident

    async def _switch_off(self, actor: Actor, user_id: UUID) -> Resident:
        resident = await self._declared(user_id)
        if not resident.enabled:
            return resident
        resident.enabled = False
        await self.db.flush()
        await self._record(actor, ACTION_DISABLED, user_id)
        return resident

    async def _declared(self, user_id: UUID) -> Resident:
        """The row of an account once declared lived in, held for the caller's write."""
        resident = await self.repository.get(user_id, for_update=True)
        if resident is None:
            raise ResourceNotFoundError(_AUDIT_RESOURCE, resource_id=user_id)
        return resident

    async def _is_administrator(self, user_id: UUID) -> bool:
        """Whether an existing account is an administrator's; an absent one is refused."""
        found = (
            await self.db.execute(
                select(User.is_superuser).where(User.id == user_id, User.deleted_at.is_(None))
            )
        ).first()
        if found is None:
            raise_user_not_found(user_id)
        return bool(found[0])

    async def _record(self, actor: Actor, action: str, user_id: UUID, **facts: bool) -> None:
        """Write the act's line of the admin audit log: facts, never an administrator's words."""
        await self._users.create_audit_log(
            admin_user_id=actor.user_id,
            action=action,
            resource_type=_AUDIT_RESOURCE,
            resource_id=user_id,
            details=dict(facts) or None,
            ip_address=actor.ip_address,
            user_agent=actor.user_agent,
        )
        logger.info(
            "resident_admin_act",
            action=action,
            user_id=str(user_id),
            admin_user_id=str(actor.user_id),
        )


def pause_note_of(resident: Resident) -> str | None:
    """The pause's reason as the administrator wrote it; None when there is none to read."""
    if resident.pause_note_encrypted is None:
        return None
    try:
        return decrypt_data(resident.pause_note_encrypted)
    except ValueError:
        # Sealed under a key the instance no longer holds: the pause itself is still told.
        logger.warning("resident_pause_note_unreadable", user_id=str(resident.user_id))
        return None


def _administrators_trigger(resident: Resident) -> WakeTrigger:
    """Why a wake an administrator made due is due: the account's birth until it ran once."""
    return WakeTrigger.BIRTH if resident.last_ended_at is None else WakeTrigger.MANUAL

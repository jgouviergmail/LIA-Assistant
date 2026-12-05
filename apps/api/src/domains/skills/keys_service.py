"""Keeping a skill's keys, and handing them to the run that needs them.

Two readers of one table (ADR-327 amendment 2026-12-04):

- the person's screen — :class:`SkillKeyService`: list, write, delete, under the
  instance's cap, on the request's session;
- a command's run — :func:`keys_for_run` and :func:`offered_keys`: what the
  person typed for the skill whose command runs (its own keys first, then its
  plugin's), read on a short session of their own that is closed before any
  container starts (ADR-304).

A key LEAVES this module in exactly one place, :func:`keys_for_run`, at the
moment a run is planned. The listing reads the last characters of a long key and
nothing more; the prompt line reads a name, a host and a header, never the key.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    SKILL_KEY_DEFAULT_HEADER,
    SKILL_KEY_NAME_MAX_CHARS,
    SKILL_KEYS_LOCK_SCOPE,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.agents.python_sandbox.egress.hosts import RunKey
from src.domains.skills.exceptions import (
    raise_skill_key_invalid,
    raise_skill_key_not_found,
    raise_skill_keys_limit_reached,
)
from src.domains.skills.keys import (
    MIN_SECRET_CHARS,
    InvalidSkillKey,
    valid_header,
    valid_host,
    valid_name,
    valid_value,
)
from src.domains.skills.keys_repository import KeyScope, SkillKeyRepository
from src.domains.skills.keys_schemas import SkillKeysResponse, SkillKeyView, SkillKeyWrite
from src.domains.skills.models import SkillKey
from src.domains.skills.repository import SkillRepository
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: A key shorter than this shows no hint: its last characters would be too much of it.
_HINT_MIN_CHARS = 16
_HINT_CHARS = 4


@dataclass(frozen=True, slots=True)
class OfferedKey:
    """A key as a prompt names it: where it travels, never what it is.

    Attributes:
        name: The environment variable the command reads.
        host: The host it may travel to.
        header_name: The header it may travel in.
    """

    name: str
    host: str
    header_name: str


def _hint(encrypted: str) -> str:
    """The key's last characters, when showing them reveals nothing."""
    try:
        value = decrypt_data(encrypted)
    except ValueError:
        return ""
    return value[-_HINT_CHARS:] if len(value) >= _HINT_MIN_CHARS else ""


def _view(row: SkillKey) -> SkillKeyView:
    return SkillKeyView(
        name=row.name,
        host=row.host,
        header_name=row.header_name,
        value_hint=_hint(row.encrypted_value),
        updated_at=row.updated_at,
    )


class SkillKeyService:
    """The keys a person keeps for one skill, or for one plugin."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the service to the request's session.

        Args:
            db: The session the route owns.
        """
        self.db = db
        self.repository = SkillKeyRepository(db)

    async def skill_scope(self, user_id: UUID, skill_id: UUID) -> KeyScope | None:
        """The scope of a skill this account may keep keys for, or ``None``.

        Args:
            user_id: The account.
            skill_id: The skill the route names.

        Returns:
            The scope: the person's own skill, or a system skill left available.
        """
        skill = await self.repository.visible_skill(user_id, skill_id)
        return None if skill is None else KeyScope(user_id=user_id, skill_id=skill.id)

    async def listing(self, scope: KeyScope, *, network_available: bool) -> SkillKeysResponse:
        """Every key of the scope, with the bounds a writer is held to.

        Args:
            scope: Whose keys, for what.
            network_available: Whether a command may reach the network now.

        Returns:
            The listing — the whole set: it is capped.
        """
        rows = await self.repository.list_for(scope)
        return SkillKeysResponse(
            keys=[_view(row) for row in rows],
            max_keys=settings.skill_keys_max_per_scope,
            name_max_chars=SKILL_KEY_NAME_MAX_CHARS,
            value_min_chars=MIN_SECRET_CHARS,
            value_max_chars=settings.skill_key_value_max_chars,
            default_header=SKILL_KEY_DEFAULT_HEADER,
            network_available=network_available,
        )

    async def put(self, scope: KeyScope, name: str, write: SkillKeyWrite) -> SkillKeyView:
        """Keep a key under ``name`` — a new one within the cap, or a replacement.

        Counted and written under the account's lock: two writes cannot both
        slip past the cap, nor insert the same name twice.

        Args:
            scope: Whose key, for what.
            name: The environment variable the command reads.
            write: The key, its host and its header.

        Returns:
            The stored key, as its owner reads it.

        Raises:
            HTTPException: 422 for a field the screen must correct, when the
                scope already keeps as many keys as it may, or when the instance
                keeps none at all.
        """
        cap = settings.skill_keys_max_per_scope
        if cap <= 0:
            # The instance keeps no key: one kept before is still read and
            # deleted (ADR-280), never rewritten — no run would carry it.
            raise_skill_keys_limit_reached(cap)
        try:
            name = valid_name(name)
            host = valid_host(write.host)
            header = valid_header(write.header_name)
            value = valid_value(
                write.value.get_secret_value(), max_chars=settings.skill_key_value_max_chars
            )
        except InvalidSkillKey as refusal:
            raise_skill_key_invalid(refusal.field, refusal.reason)
        await hold_owner_lock(self.db, SKILL_KEYS_LOCK_SCOPE, scope.user_id)
        row = await self.repository.named(scope, name)
        if row is None:
            if await self.repository.count_for(scope) >= cap:
                raise_skill_keys_limit_reached(cap)
            row = SkillKey(
                user_id=scope.user_id,
                skill_id=scope.skill_id,
                plugin_id=scope.plugin_id,
                name=name,
                host=host,
                header_name=header,
                encrypted_value=encrypt_data(value),
            )
            self.db.add(row)
        else:
            row.host = host
            row.header_name = header
            row.encrypted_value = encrypt_data(value)
        await self.db.flush()
        await self.db.refresh(row)
        logger.info(
            "skill_key_written",
            user_id=str(scope.user_id),
            scope="skill" if scope.skill_id is not None else "plugin",
        )
        return _view(row)

    async def delete(self, scope: KeyScope, name: str) -> None:
        """Forget the key of that name.

        Args:
            scope: Whose key, for what.
            name: The variable's name.

        Raises:
            HTTPException: 404 when the scope keeps no such key.
        """
        if not await self.repository.remove(scope, name):
            raise_skill_key_not_found()
        logger.info(
            "skill_key_deleted",
            user_id=str(scope.user_id),
            scope="skill" if scope.skill_id is not None else "plugin",
        )


@dataclass(frozen=True, slots=True)
class _Stored:
    """A key row read for a run, detached from its session."""

    name: str
    host: str
    header_name: str
    encrypted_value: str = field(repr=False)


async def _stored_for(user_id: UUID, entry: Mapping[str, Any]) -> list[_Stored]:
    """The keys of the skill ``entry`` resolved to — one per name, its own first.

    Read on a short session of its own and copied out of it before it closes:
    nothing of a session survives into the run (ADR-304). A skill's own key
    wins over its plugin's of the same name (the rows come so ordered).
    """
    if settings.skill_keys_max_per_scope <= 0:
        return []
    kept: dict[str, _Stored] = {}
    async with get_db_context() as db:
        skill = await SkillRepository(db).resolve_for_user(user_id, str(entry.get("name", "")))
        if skill is None:
            return []
        rows = await SkillKeyRepository(db).for_run(
            user_id, skill_id=skill.id, plugin_id=skill.plugin_id
        )
        for row in rows:
            kept.setdefault(
                row.name, _Stored(row.name, row.host, row.header_name, row.encrypted_value)
            )
    return list(kept.values())


async def offered_keys(user_id: UUID, entry: Mapping[str, Any]) -> tuple[OfferedKey, ...]:
    """The keys a prompt may name for this skill — never their values.

    Args:
        user_id: The account whose turn it is.
        entry: The skill the person's name resolved to (a ``SkillsCache`` entry).

    Returns:
        Name, host and header of each key, a skill's own before its plugin's.
    """
    return tuple(
        OfferedKey(row.name, row.host, row.header_name) for row in await _stored_for(user_id, entry)
    )


async def keys_for_run(user_id: UUID, entry: Mapping[str, Any]) -> tuple[RunKey, ...]:
    """The keys a command of this skill may carry, decrypted for the proxy.

    Args:
        user_id: The account whose turn runs the command.
        entry: The skill the person's name resolved to (a ``SkillsCache`` entry).

    Returns:
        The keys. One that cannot be decrypted (the instance's encryption key
        changed) is left out and counted in the log: the command then meets the
        service without it, as it would with no key typed.
    """
    keys: list[RunKey] = []
    unreadable = 0
    for row in await _stored_for(user_id, entry):
        try:
            value = decrypt_data(row.encrypted_value)
        except ValueError:
            unreadable += 1
            continue
        keys.append(RunKey(name=row.name, host=row.host, header_name=row.header_name, value=value))
    if unreadable:
        logger.warning("skill_keys_unreadable", user_id=str(user_id), unreadable=unreadable)
    return tuple(keys)


__all__ = ["OfferedKey", "SkillKeyService", "keys_for_run", "offered_keys"]

"""Reads and writes of the skill keys (ADR-327 amendment 2026-12-04).

A key belongs to ONE scope of ONE account: a skill, or a plugin whose skills all
read it. Every statement filters on the account first — a system skill is shared
by everyone, and its keys never are.

The cap is an aggregate over the whole scope (ADR-185), counted by the service
under the account's lock, so two writes cannot both slip past it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.skills.models import Skill, SkillKey


@dataclass(frozen=True, slots=True)
class KeyScope:
    """Whose keys, and for what: one skill, or one plugin.

    Built by the route that checked the account may keep keys there: the
    skills' route for a skill, the plugins' for a plugin (which this domain
    never imports).

    Attributes:
        user_id: The account. Every read and write filters on it.
        skill_id: The skill, when the keys are one skill's.
        plugin_id: The plugin, when its skills all read the keys.
    """

    user_id: UUID
    skill_id: UUID | None = None
    plugin_id: UUID | None = None

    def where(self) -> ColumnElement[bool]:
        """The filter of this scope's rows."""
        target = (
            SkillKey.skill_id == self.skill_id
            if self.skill_id is not None
            else SkillKey.plugin_id == self.plugin_id
        )
        return and_(SkillKey.user_id == self.user_id, target)


class SkillKeyRepository(BaseRepository[SkillKey]):
    """The keys of one account's skills and plugins."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, SkillKey)

    async def visible_skill(self, user_id: UUID, skill_id: UUID) -> Skill | None:
        """The skill, when this account may keep keys for it.

        Its own skill, or a system skill the administrator left available —
        never another person's.

        Args:
            user_id: The account.
            skill_id: The skill named by the route.

        Returns:
            The skill, or ``None``.
        """
        statement = select(Skill).where(
            Skill.id == skill_id,
            or_(
                Skill.owner_id == user_id,
                and_(Skill.owner_id.is_(None), Skill.admin_enabled.is_(True)),
            ),
        )
        return (await self.db.execute(statement)).scalar_one_or_none()

    async def list_for(self, scope: KeyScope) -> Sequence[SkillKey]:
        """Every key of the scope, by name — the whole set (it is capped)."""
        statement = select(SkillKey).where(scope.where()).order_by(SkillKey.name, SkillKey.id)
        return (await self.db.execute(statement)).scalars().all()

    async def count_for(self, scope: KeyScope) -> int:
        """How many keys the scope keeps — the figure the cap reads."""
        statement = select(func.count()).select_from(SkillKey).where(scope.where())
        return int((await self.db.execute(statement)).scalar_one())

    async def named(self, scope: KeyScope, name: str) -> SkillKey | None:
        """The key of that name in the scope, or ``None``."""
        statement = select(SkillKey).where(scope.where(), SkillKey.name == name)
        return (await self.db.execute(statement)).scalar_one_or_none()

    async def remove(self, scope: KeyScope, name: str) -> bool:
        """Delete the key of that name; whether one was there."""
        statement = (
            delete(SkillKey).where(scope.where(), SkillKey.name == name).returning(SkillKey.id)
        )
        return (await self.db.execute(statement)).scalar_one_or_none() is not None

    async def forget_skill(self, user_id: UUID, skill_id: UUID) -> int:
        """Delete every key the account typed for one skill; how many went.

        Called when the skill's bytes change hands (an import through another
        channel): a key typed for one author's skill is not the next one's.

        Args:
            user_id: The skill's owner.
            skill_id: The skill.

        Returns:
            The number of keys deleted.
        """
        statement = (
            delete(SkillKey)
            .where(SkillKey.user_id == user_id, SkillKey.skill_id == skill_id)
            .returning(SkillKey.id)
        )
        return len((await self.db.execute(statement)).scalars().all())

    async def for_run(
        self, user_id: UUID, *, skill_id: UUID, plugin_id: UUID | None
    ) -> Sequence[SkillKey]:
        """The keys a command of this skill may carry: its own, and its plugin's.

        Args:
            user_id: The account whose turn runs the command.
            skill_id: The skill.
            plugin_id: The plugin that installed it, if any.

        Returns:
            The rows, the skill's own FIRST — a reader keeps the first of a name.
        """
        target = SkillKey.skill_id == skill_id
        if plugin_id is not None:
            target = or_(target, SkillKey.plugin_id == plugin_id)
        statement = (
            select(SkillKey)
            .where(SkillKey.user_id == user_id, target)
            .order_by(SkillKey.skill_id.is_(None), SkillKey.name, SkillKey.id)
        )
        return (await self.db.execute(statement)).scalars().all()


__all__ = ["KeyScope", "SkillKeyRepository"]

"""The keys of ONE skill, in that skill's own screen (ADR-327 amendment 2026-12-04).

A person types the key a command of the skill needs: the environment variable
it reads, the host it may travel to, the header it travels in. The key is
write-only — no route returns it — and it never enters the sandbox: a command
holds a per-run token the egress proxy swaps on that host alone (ADR-298).

A skill is named by its id and resolved for the ACCOUNT: its own skill, or a
system skill left available. Anything else answers 404 — another person's skill
does not exist here. The keys typed for a system skill are the person's own:
nobody else reads them.

The skills' switch guards the ACT — keeping a key — and never the record
(ADR-280): with the feature switched off, a person still reads what they stored
and still deletes it. A key is a secret; nobody is left unable to withdraw one.

The keys of a plugin, read by all its skills, are the plugins' routes
(``plugins/keys_router.py``): this domain never imports that one.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import SKILL_KEY_NAME_MAX_CHARS
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.skills.command_network import network_available
from src.domains.skills.exceptions import raise_skill_not_found
from src.domains.skills.keys_repository import KeyScope
from src.domains.skills.keys_schemas import SkillKeysResponse, SkillKeyView, SkillKeyWrite
from src.domains.skills.keys_service import SkillKeyService
from src.domains.users.models import User

router = APIRouter(prefix="/skills", tags=["Skills"])

#: The variable's name, as the path carries it (validated by the service).
KeyName = Path(
    ...,
    # An outer guard: the service refuses a name by its reason, which the screen translates.
    max_length=SKILL_KEY_NAME_MAX_CHARS * 2,
    description="The variable's name.",
)


async def _scope(service: SkillKeyService, user: User, skill_id: UUID) -> KeyScope:
    """The scope of a skill this account may keep keys for, or 404."""
    scope = await service.skill_scope(user.id, skill_id)
    if scope is None:
        raise_skill_not_found(str(skill_id))
    return scope


@router.get(
    "/{skill_id}/keys",
    response_model=SkillKeysResponse,
    summary="List the keys a person keeps for a skill",
)
async def list_skill_keys(
    skill_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> SkillKeysResponse:
    """The skill's keys — never their values — and the bounds a writer is held to."""
    service = SkillKeyService(db)
    scope = await _scope(service, user, skill_id)
    return await service.listing(scope, network_available=await network_available())


@router.put(
    "/{skill_id}/keys/{name}",
    response_model=SkillKeyView,
    summary="Keep a key for a skill (created, or replaced)",
    # The act: switched off, no key is kept. Reading and deleting stay open.
    dependencies=capability_dependencies(PlatformCapability.SKILLS),
)
async def put_skill_key(
    skill_id: UUID,
    write: SkillKeyWrite,
    name: str = KeyName,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> SkillKeyView:
    """Keep the key under ``name``: a new one within the cap, or a replacement."""
    service = SkillKeyService(db)
    return await service.put(await _scope(service, user, skill_id), name, write)


@router.delete(
    "/{skill_id}/keys/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget a key of a skill",
)
async def delete_skill_key(
    skill_id: UUID,
    name: str = KeyName,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Forget the key of that name; 404 when the skill keeps none."""
    service = SkillKeyService(db)
    await service.delete(await _scope(service, user, skill_id), name)

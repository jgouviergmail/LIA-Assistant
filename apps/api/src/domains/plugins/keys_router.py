"""The keys of ONE plugin, read by every skill it installed (ADR-327 amendment 2026-12-04).

A plugin often installs several skills that call one service: its key is typed
once, in the plugin's own screen, and each of its skills' commands may carry it.
A skill's own key of the same name wins over its plugin's.

The rules, the storage and the cap are the skills' (``skills/keys_service``):
this router only says WHOSE keys — a plugin this account installed, 404
otherwise — exactly as ``skills/keys_router`` does for a skill, with the same
guard: the skills' switch refuses the ACT of keeping a key, never the reading
or the deleting of one already stored (ADR-280).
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
from src.domains.plugins.exceptions import raise_plugin_not_found
from src.domains.plugins.repository import UserPluginRepository
from src.domains.skills.command_network import network_available
from src.domains.skills.keys_repository import KeyScope
from src.domains.skills.keys_schemas import SkillKeysResponse, SkillKeyView, SkillKeyWrite
from src.domains.skills.keys_service import SkillKeyService
from src.domains.users.models import User

router = APIRouter(prefix="/plugins", tags=["plugins"])

#: The variable's name, as the path carries it (validated by the service).
KeyName = Path(
    ...,
    # An outer guard: the service refuses a name by its reason, which the screen translates.
    max_length=SKILL_KEY_NAME_MAX_CHARS * 2,
    description="The variable's name.",
)


async def _scope(db: AsyncSession, user: User, plugin_id: UUID) -> KeyScope:
    """The scope of a plugin this account installed, or 404."""
    plugin = await UserPluginRepository(db).get_by_id(plugin_id)
    if plugin is None or plugin.user_id != user.id:
        raise_plugin_not_found(str(plugin_id))
    return KeyScope(user_id=user.id, plugin_id=plugin.id)


@router.get(
    "/{plugin_id}/keys",
    response_model=SkillKeysResponse,
    summary="List the keys a person keeps for a plugin",
)
async def list_plugin_keys(
    plugin_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> SkillKeysResponse:
    """The plugin's keys — never their values — and the bounds a writer is held to."""
    scope = await _scope(db, user, plugin_id)
    return await SkillKeyService(db).listing(scope, network_available=await network_available())


@router.put(
    "/{plugin_id}/keys/{name}",
    response_model=SkillKeyView,
    summary="Keep a key for a plugin (created, or replaced)",
    # A plugin's keys are its SKILLS' keys: their switch guards the act.
    dependencies=capability_dependencies(PlatformCapability.SKILLS),
)
async def put_plugin_key(
    plugin_id: UUID,
    write: SkillKeyWrite,
    name: str = KeyName,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> SkillKeyView:
    """Keep the key under ``name``: a new one within the cap, or a replacement."""
    scope = await _scope(db, user, plugin_id)
    return await SkillKeyService(db).put(scope, name, write)


@router.delete(
    "/{plugin_id}/keys/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget a key of a plugin",
)
async def delete_plugin_key(
    plugin_id: UUID,
    name: str = KeyName,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Forget the key of that name; 404 when the plugin keeps none."""
    scope = await _scope(db, user, plugin_id)
    await SkillKeyService(db).delete(scope, name)

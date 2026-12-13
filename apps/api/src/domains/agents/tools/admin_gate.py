"""Shared superuser gate for admin-only agent tools.

Single implementation of the check the DevOps tool pioneered (extracted for
the diagnostics tools — factorisation, not duplication). Fail-secure: any
failure (missing user, invalid id, DB error) resolves to False.

Two readers, one fact. A tool checks it at the call, because a privilege must
hold at the moment the server is touched; the turn's catalogue checks it when
the turn is built (:func:`without_admin_only_tools`), because a tool an
account can only be refused is one its planner must never be offered — the
domain's ``requires_admin`` declaration was read by nothing, so every
account's planner was handed the operations tools and spent a step learning
they were not for it.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY, domain_of_agent
from src.infrastructure.database.session import get_db_context

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ToolManifest

logger = structlog.get_logger(__name__)

#: The domain metadata key that declares a tool family admin-only.
REQUIRES_ADMIN_KEY = "requires_admin"

#: Agent names are a small set, the person's MCP servers apart: bounded so a
#: long-lived worker never keeps one entry per server name it ever met.
_AGENT_CACHE_SIZE = 2048


async def user_is_superuser(user_id: str) -> bool:
    """Check whether the user has superuser privileges (one indexed read).

    Args:
        user_id: User UUID string (any failure to parse resolves to False).

    Returns:
        True only for an existing user with ``is_superuser`` set.
    """
    try:
        from src.domains.users.models import User

        async with get_db_context() as db:
            user = await db.get(User, UUID(str(user_id)))
            if user is None:
                return False
            return bool(user.is_superuser)
    except Exception as exc:
        logger.warning("admin_gate_check_failed", user_id=str(user_id), error=str(exc))
        return False


@lru_cache(maxsize=_AGENT_CACHE_SIZE)
def agent_is_admin_only(agent: str) -> bool:
    """Whether an agent's domain declares its tools for administrators alone.

    Args:
        agent: A manifest's agent name.

    Returns:
        True when the taxonomy's domain for that agent carries ``requires_admin``.
    """
    domain = domain_of_agent(agent)
    config = DOMAIN_REGISTRY.get(domain) if domain else None
    return config is not None and config.metadata.get(REQUIRES_ADMIN_KEY) is True


async def without_admin_only_tools(
    manifests: Sequence[ToolManifest], user_id: UUID
) -> list[ToolManifest]:
    """The manifests an account may be offered, the admin-only ones withheld from the others.

    The account is asked about (one indexed read) only when the catalogue
    holds an admin-only tool: an instance that mounts none pays nothing.

    Args:
        manifests: The manifests offered so far.
        user_id: The account the turn serves.

    Returns:
        Every manifest for an administrator; the others' catalogue without the
        admin-only families. A check that fails withholds them (fail-secure).
    """
    if not any(agent_is_admin_only(manifest.agent) for manifest in manifests):
        return list(manifests)
    if await user_is_superuser(str(user_id)):
        return list(manifests)
    return [manifest for manifest in manifests if not agent_is_admin_only(manifest.agent)]

"""Whether the person connected a provider of a category: what offers a provider-backed kind.

Read in the connectors' own cached resolution, in a unit of work that closes before any provider
is asked (ADR-304): no request reaches a provider here. A kind a person never connected brings
neither card nor filter (owner decision 2026-12-14).
"""

from __future__ import annotations

from uuid import UUID

from src.domains.connectors.provider_resolver import resolve_active_connector
from src.domains.connectors.session_scope import DetachedConnectorService


async def connected(user_id: UUID, category: str) -> bool:
    """Whether ``user_id`` has an active connector of ``category`` (``calendar``, ``tasks``…).

    Args:
        user_id: The account.
        category: A functional category of the connectors.

    Returns:
        True when one of its providers is active for the account.
    """
    async with DetachedConnectorService().unit_of_work() as service:
        return await resolve_active_connector(user_id, category, service) is not None

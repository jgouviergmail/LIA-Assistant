"""What LIA created at managed platforms in a person's name, erased with their account.

Every platform declares its erasure here (a test holds the table complete against
``ManagedPlatform``), and the account erasure reaches it through its cleanup port, so
``users`` imports nothing of ``user_mcp``. Best effort, like every external step of an
erasure: a platform that fails is logged by its error's type and never fails the rest.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from types import MappingProxyType
from typing import Final
from uuid import UUID

from src.domains.user_mcp.composio.erasure import erase_composio_account
from src.domains.user_mcp.platforms import ManagedPlatform
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: Each platform's erasure: what it deleted at the vendor, counted.
ERASERS: Final[Mapping[ManagedPlatform, Callable[[UUID], Awaitable[int]]]] = MappingProxyType(
    {ManagedPlatform.COMPOSIO: erase_composio_account}
)


async def erase_platform_accounts(owner: UUID) -> None:
    """Erase, at every managed platform, what LIA created for the person.

    Never raises but a cancellation.

    Args:
        owner: The account being erased.
    """
    for platform, erase in ERASERS.items():
        try:
            removed = await erase(owner)
        except Exception as error:
            logger.warning(
                "platform_erasure_failed",
                platform=platform.value,
                user_id=str(owner),
                error_type=type(error).__name__,
            )
            continue
        logger.info(
            "platform_erasure_done", platform=platform.value, user_id=str(owner), removed=removed
        )


__all__ = ["ERASERS", "erase_platform_accounts"]

"""Whether LIA's own mailbox is offered right now (spec 2026-12-23).

One predicate for everything the capability gates — the sweep that reads the mailboxes,
the door an e-mail leaves through, the notification channel: the deployment's ceiling
(``LIA_MAILBOX_ENABLED``) AND the operator's switch (``PlatformCapability.LIA_MAILBOX``),
both read at the act. Switched off, the capability goes and every record stays (ADR-280).
"""

from __future__ import annotations

from src.core.config import settings
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled

__all__ = ["mailbox_offered"]


async def mailbox_offered() -> bool:
    """Read both the deployment's ceiling and the operator's switch, at the act.

    Returns:
        Whether LIA may read its mailboxes and write from them now.
    """
    return settings.lia_mailbox_enabled and await is_capability_enabled(
        PlatformCapability.LIA_MAILBOX
    )

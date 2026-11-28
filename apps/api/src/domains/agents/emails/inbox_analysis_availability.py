"""The inbox analysis tool is offered to an account whose analysis is on (L10b, 2026-11-25).

What the tool reads is the person's own analysis: switched off, it holds nothing to say, and
offered anyway it would answer « off » to a question the mail tools answer as they did before
it existed — the list's sort chip reasons the same way (L10a: where the analysis does not cover
the list, the chip weighs it as before). So the turn offers it only where the person turned the
analysis on: one indexed read, made only when the tool is on offer (``turn_catalogue``); a read
that fails withholds it (fail closed: the mail tools still answer). The instance's bounds removed
it before this, where the analysis is not offered: the deployment flag leaves it unregistered,
the operator's switch names it (``CapabilitySpec.tools``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy.exc import SQLAlchemyError

from src.domains.agents.emails.inbox_analysis_manifest import INBOX_ANALYSIS_TOOL_NAME
from src.domains.mail_analysis.availability import switched_on_by

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ToolManifest

logger = structlog.get_logger(__name__)


async def without_unanalysed_inbox(
    manifests: Sequence[ToolManifest], owner: UUID
) -> list[ToolManifest]:
    """The turn's manifests, the inbox analysis tool withheld while the person's analysis is off.

    Args:
        manifests: What the turn would offer.
        owner: Whose turn.

    Returns:
        The manifests, minus the inbox analysis tool when their analysis is off.
    """
    if not any(manifest.name == INBOX_ANALYSIS_TOOL_NAME for manifest in manifests):
        return list(manifests)
    try:
        if await switched_on_by(owner):
            return list(manifests)
    except (SQLAlchemyError, OSError, TimeoutError) as failure:
        logger.debug("inbox_analysis_switch_unread", error_type=type(failure).__name__)
    return [manifest for manifest in manifests if manifest.name != INBOX_ANALYSIS_TOOL_NAME]


__all__ = ["without_unanalysed_inbox"]

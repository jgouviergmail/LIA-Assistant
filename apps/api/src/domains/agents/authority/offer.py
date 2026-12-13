"""What a card offers to stop asking about: its act and every target it reaches (ADR-418).

The card's « Confirm and stop asking » button exists only where this answers something, and
its second step lists exactly what LIA would no longer ask about — the act and each target,
read by the same reader the grants are matched with (``authority/acts``). A lot confirmed
whole offers nothing: one click would grant targets the person never saw one by one. The
offer travels on the action request under ``FIELD_STANDING_OFFER`` (``core/field_names``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.core.config import settings
from src.domains.agents.authority.acts import act_reach


def standing_offer(draft_type: str, draft_content: Mapping[str, Any]) -> dict[str, Any] | None:
    """The act and targets a « stop asking » on this draft would grant.

    Args:
        draft_type: The draft's type.
        draft_content: What its card shows.

    Returns:
        ``{"act": ..., "targets": [{"kind": ..., "key": ...}]}``, or None when the operator
        switched grants off or the draft always asks.
    """
    if not settings.act_authorizations_enabled:
        return None
    reach = act_reach(draft_type, draft_content)
    if reach is None:
        return None
    return {
        "act": reach.act.value,
        "targets": [{"kind": target.kind.value, "key": target.key} for target in reach.targets],
    }

"""A mail filter's own rules, without I/O: what it needs to exist, and its one-line summary.

Shared by the tool that drafts a filter (``tools/mailbox_settings_tools``) and by the rule that
holds an edited draft to the same refusals (``services/hitl/draft_edit_rules``): one
vocabulary of criteria, one reading of « could this filter be created ».
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

#: What a filter LIA creates may match on, as its draft stores it.
FILTER_CRITERIA_KEYS: Final[tuple[str, ...]] = ("from", "subject", "query")


def filter_summary(criteria: Mapping[str, object], label_name: str, archive: bool) -> str:
    """Compact neutral one-line summary for the draft card label.

    Args:
        criteria: What the filter matches.
        label_name: The label it applies, when it applies one.
        archive: Whether it skips the inbox.

    Returns:
        ``from:… subject:… → label``; the arrow and its target only when there is one.
    """
    parts = [
        f"{key}:{value}" for key, value in criteria.items() if value and isinstance(value, str)
    ]
    target = label_name or ("archive" if archive else "")
    joined = " ".join(parts)
    return f"{joined} → {target}" if target else joined


def filter_refusal(criteria: Mapping[str, str], *, has_action: bool, outlook: bool) -> str | None:
    """Why this filter cannot be drafted: nothing a repair could invent.

    A filter needs something to match and something to do, and no Outlook rule can read a
    Gmail search.

    Args:
        criteria: The non-empty criteria asked for.
        has_action: Whether it labels, archives or marks as read.
        outlook: Whether the active mailbox is Outlook's.

    Returns:
        The refusal's code, or None when the filter can be created.
    """
    if not criteria:
        return "criteria_required"
    if not has_action:
        return "action_required"
    if "query" in criteria and outlook:
        return "query_not_supported"
    return None


__all__ = ["FILTER_CRITERIA_KEYS", "filter_refusal", "filter_summary"]

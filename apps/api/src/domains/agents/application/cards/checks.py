"""What an envelope must hold for its card to be drawn at all (ADR-410).

An approved change is read from an envelope the application sealed. A card
whose sides disagree — a creation with something already there, an update whose
two sides do not carry the same stored thing — says it is unavailable instead
of showing a state nobody approved. The shapes of that agreement are few; a
view names the one it needs (``View.consistent``).
"""

from __future__ import annotations

from collections.abc import Callable

from pydantic import JsonValue

from src.domains.agents.application.draft_models import ApplicationActionDraftContent

__all__ = [
    "Check",
    "agrees_with_its_snapshot",
    "creates_its_own",
    "every",
    "shares",
    "starts_from",
    "starts_from_nothing",
]

#: Whether an envelope's sides agree, for one view.
Check = Callable[[ApplicationActionDraftContent], bool]


def starts_from_nothing(root: str) -> Check:
    """Nothing stood before: an export, a run, a thing to create.

    Args:
        root: The envelope key the operation fills.

    Returns:
        The check.
    """
    return starts_from(root, None)


def starts_from(root: str, value: JsonValue) -> Check:
    """What stood before is exactly one value (an export not asked yet: ``False``).

    Args:
        root: The envelope key.
        value: What it must hold before the operation.

    Returns:
        The check.
    """

    def check(draft: ApplicationActionDraftContent) -> bool:
        return draft.before == {root: value}

    return check


def creates_its_own(root: str) -> Check:
    """Nothing stood before, and the thing created carries the command's own identity.

    Args:
        root: The envelope key holding the thing to create.

    Returns:
        The check.
    """

    def check(draft: ApplicationActionDraftContent) -> bool:
        created = draft.after.get(root)
        return (
            draft.before == {root: None}
            and isinstance(created, dict)
            and created.get("id") == str(draft.command_id)
        )

    return check


def shares(root: str, *keys: str) -> Check:
    """Both sides carry the same values under these keys: the stored thing, the request.

    Args:
        root: The envelope key holding the thing on both sides.
        keys: What the two sides must share.

    Returns:
        The check.
    """

    def check(draft: ApplicationActionDraftContent) -> bool:
        before, after = draft.before.get(root), draft.after.get(root)
        if not isinstance(before, dict) or not isinstance(after, dict):
            return False
        return all(before.get(key) == after.get(key) for key in keys)

    return check


def agrees_with_its_snapshot(root: str, field: str) -> Check:
    """What stands before is what the stored snapshot (``expected``) says of one field.

    Args:
        root: The envelope key holding the thing.
        field: The field the operation changes, which the snapshot also holds.

    Returns:
        The check.
    """

    def check(draft: ApplicationActionDraftContent) -> bool:
        before = draft.before.get(root)
        expected = before.get("expected") if isinstance(before, dict) else None
        return (
            isinstance(before, dict)
            and isinstance(expected, dict)
            and field in before
            and before[field] == expected.get(field)
        )

    return check


def every(*checks: Check) -> Check:
    """All of several checks.

    Args:
        checks: The checks the envelope must pass.

    Returns:
        The check.
    """

    def check(draft: ApplicationActionDraftContent) -> bool:
        return all(one(draft) for one in checks)

    return check

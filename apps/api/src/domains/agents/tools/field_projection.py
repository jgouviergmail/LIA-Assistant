"""The provider fields a read request sends — and its reading then declares.

Calendar, Drive and Contacts tools each copied the same three lines: the caller's
``fields`` or the tool's default, with the fields a card cannot be drawn without
put first. One function now, read by the request AND by the ``coverage`` the
reading declares to the registry's merge door (ADR-022 amendment 2026-12-04), so
the projection sent and the projection declared cannot drift.
"""

from __future__ import annotations

from collections.abc import Sequence

__all__ = ["projected_fields"]


def projected_fields(
    fields: Sequence[str] | None,
    default: Sequence[str],
    required: Sequence[str] = (),
) -> list[str]:
    """The projection a read request sends.

    Args:
        fields: The fields the caller asked for; None or empty selects the default.
        default: The tool's default projection.
        required: Fields every reading needs to be drawn (an event's title, a
            contact's name); each one missing is put first, as the tools did.

    Returns:
        A new list, the caller's order kept.
    """
    chosen = list(fields) if fields else list(default)
    for name in required:
        if name not in chosen:
            chosen = [name, *chosen]
    return chosen

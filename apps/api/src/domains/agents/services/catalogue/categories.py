"""The category a planner catalogue seats a tool by: the registry's, read through one door.

ADR-256 amendment 2026-11-30. Both catalogue strategies used to guess a NATIVE tool's
category from substrings of its name and ignored what its manifest declares: over the 343
tools of the default native catalogue the guess disagreed with the declaration on 102
seats, 80 of them tools that act (``share_file_tool``, ``organize_emails_tool``, declared
``update``, were utilities). A native tool is now seated by
:func:`~src.domains.agents.registry.catalogue.get_tool_category`, translated into the
seats' vocabulary, the one ``INTENT_CATEGORIES``, the « for each » rule and the token
estimates speak: a read is a ``search``, a system tool a ``utility``.

A third-party (MCP) tool's declared mutation also decides its seat (amendment
2026-11-30 (c)). Without an actionable annotation it keeps the historical name
reading; the server's read-only claim never weakens the mutation classification.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from src.domains.agents.registry.catalogue import (
    ToolManifest,
    get_tool_category,
    is_third_party_tool,
)

#: Registry categories the seats name otherwise; every other category is its own seat name.
_SEAT_NAMES: Final[Mapping[str, str]] = {"readonly": "search", "system": "utility"}

#: The seat a third-party name earns by the first word group it contains, in this order.
_THIRD_PARTY_SEAT_WORDS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("create", ("create", "add_")),
    ("update", ("update", "modify", "edit", "apply")),
    ("delete", ("delete", "remove")),
    ("send", ("send", "reply", "forward")),
    ("search", ("search", "find", "list", "detail")),
)


def _third_party_seat(name: str) -> str:
    """The seat the catalogue has always given a name LIA does not own.

    Args:
        name: The third-party tool's name.

    Returns:
        ``create``, ``update``, ``delete``, ``send``, ``search`` or ``utility``.
    """
    lowered = name.lower()
    for seat, words in _THIRD_PARTY_SEAT_WORDS:
        if any(word in lowered for word in words):
            return seat
    return "search" if lowered.startswith("get_") else "utility"


def selection_category(manifest: ToolManifest) -> str:
    """The seats' name for a tool's category.

    Args:
        manifest: The tool's manifest.

    Returns:
        ``search``, ``create``, ``update``, ``delete``, ``send`` or ``utility``: the
        declared category, or the historical name reading for a third-party tool
        with no declared mutation.
    """
    if is_third_party_tool(manifest) and manifest.tool_category is None:
        return _third_party_seat(manifest.name)
    category = get_tool_category(manifest)
    return _SEAT_NAMES.get(category, category)


def catalogue_token_estimate(
    tools: Iterable[Mapping[str, Any]],
    manifests: Iterable[ToolManifest],
    estimates: Mapping[str, int],
) -> int:
    """The prompt cost a seated catalogue is estimated at, by each tool's seat category.

    Args:
        tools: The seated tool entries (each carries its ``name``).
        manifests: The manifests they were seated from.
        estimates: Tokens per seat category; an unknown one counts 200, as it always did.

    Returns:
        The estimated token count.
    """
    seat_of = {manifest.name: selection_category(manifest) for manifest in manifests}
    return sum(estimates.get(seat_of.get(str(tool.get("name")), ""), 200) for tool in tools)


__all__ = ["catalogue_token_estimate", "selection_category"]

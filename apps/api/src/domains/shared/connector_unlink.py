"""What another domain removes with a connector, offered to the one unlink (ADR-427).

``connectors`` unlinks a service in ONE transaction (``connectors/removal_commands``). A
domain that keeps rows only that service gives meaning to — and may hold something at the
provider — imports ``connectors``, so the unlink cannot import it back. The domain OFFERS
its part here, and the unlink runs it in two moments:

- **in the unlink's transaction**, before the connector's row goes: the part removes its
  rows on the unlink's own session — rows and connector leave together or not at all —
  and reads there whatever its second moment needs, while the connector still exists;
- **once the unlink is committed**: the part hands back what it will do then — what is
  asked of a provider, with no session held (ADR-304). Best effort: the unlink is done,
  and whoever runs it lets nothing it raises undo the answer.

This kernel imports no domain, as ``lia_own_mail`` and ``action_sink``: a part is keyed by
the connector type's value and installed by its owner at startup (the boot proves it). A
connector no domain keeps anything for costs one dictionary read.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING, Final
from uuid import UUID

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "Afterwards",
    "UnlinkPart",
    "leave_with_connector",
    "offer_unlink_part",
    "unlink_part_is_offered",
]

#: What a part does once the unlink is committed.
Afterwards = Callable[[], Awaitable[None]]
#: A domain's part of an unlink, run on the unlink's session for the account: it removes
#: its rows and returns what it will do once the unlink is committed, or None.
UnlinkPart = Callable[["AsyncSession", UUID], Awaitable[Afterwards | None]]

#: The seam before any owner claimed it: no domain removes anything with a connector. A
#: unit test starts from it (``tests/unit/conftest.py``): the installed parts write rows.
_NOBODY: Final[Mapping[str, UnlinkPart]] = MappingProxyType({})
#: Replaced at each offer, never mutated: what was read before an offer stays what it was.
_parts: Mapping[str, UnlinkPart] = _NOBODY


def offer_unlink_part(connector_type: str, part: UnlinkPart) -> None:
    """Offer a domain's part of the unlink of one connector type (its owner, at startup).

    Args:
        connector_type: The connector type's value.
        part: Removes the domain's rows for an account on the unlink's session, and
            returns what it will do once the unlink is committed.
    """
    global _parts  # noqa: PLW0603 — one seam, installed by its owners at startup
    _parts = MappingProxyType({**_parts, connector_type: part})


def unlink_part_is_offered(connector_type: str) -> bool:
    """Whether a part is offered for a type: for the boot's guard, never to branch on."""
    return connector_type in _parts


async def leave_with_connector(
    db: AsyncSession, connector_type: str, user_id: UUID
) -> Afterwards | None:
    """Run what a domain removes with a connector, in the unlink's own transaction.

    Args:
        db: The unlink's session: nothing is committed here.
        connector_type: The type of the connector being unlinked.
        user_id: The account it belongs to.

    Returns:
        What is left to do once the unlink is committed; None when no domain keeps
        anything for this type, or its part has nothing left to do.
    """
    part = _parts.get(connector_type)
    if part is None:
        return None
    return await part(db, user_id)

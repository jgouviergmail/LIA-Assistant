"""Which connected account a ticket may be handed to (ADR-276).

Two reads of the accepted connections, both made at the WRITE that needs them:
the world moves between a ticket's creation and its next edit, so a connection
is re-resolved every time and never trusted from a stored row (D8).

Beside the service rather than inside it: the service file sits under the
logical-SLOC cap, and these two reads know nothing of a ticket's rights.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import raise_invalid_input
from src.domains.shared.name_resolution import ResolutionStatus, resolve_name
from src.domains.users.models import User
from src.domains.workboard.constants import WorkboardError


async def has_accepted_connection(db: AsyncSession, user_a: UUID, user_b: UUID) -> bool:
    """Whether the two accounts are connected, right now.

    Args:
        db: The caller's session.
        user_a: One side.
        user_b: The other side.

    Returns:
        True when an ACCEPTED connection joins them.
    """
    from src.domains.peers.repository import PeersRepository

    connections = await PeersRepository(db).list_accepted_for_user(user_a)
    return any(user_b in (connection.user_a_id, connection.user_b_id) for connection in connections)


async def resolve_connected_user(db: AsyncSession, owner_id: UUID, name: str) -> UUID:
    """The account a NAME refers to, among this user's accepted connections.

    Resolved by the one rule every directory shares
    (``shared/name_resolution``): the full name, or a first name that designates
    ONE connection. Only among ACCEPTED connections: the discovery directory is
    not an address book, and a name that matches nobody the user is connected to
    is « not connected », not « unknown person ». Ambiguity is REFUSED rather
    than guessed at: two connections called Marie make handing the ticket to the
    wrong one worse than asking.

    Args:
        db: The caller's session.
        owner_id: The board's owner.
        name: The name as the person said it.

    Returns:
        The connected account's id.

    Raises:
        ValidationError: Nobody matches, or several do.
    """
    from src.domains.peers.repository import PeersRepository

    connections = await PeersRepository(db).list_accepted_for_user(owner_id)
    peer_ids = [(c.user_b_id if c.user_a_id == owner_id else c.user_a_id) for c in connections]
    if not peer_ids:
        raise_invalid_input(WorkboardError.ASSIGNEE_NOT_CONNECTED.value)
    rows = (await db.execute(select(User.id, User.full_name).where(User.id.in_(peer_ids)))).all()
    resolution = resolve_name(name, [(full_name or "", UUID(str(uid))) for uid, full_name in rows])
    if resolution.match is not None:
        return resolution.match
    if resolution.status is ResolutionStatus.UNKNOWN:
        raise_invalid_input(WorkboardError.ASSIGNEE_NOT_CONNECTED.value)
    # `raise_invalid_input` is typed `NoReturn`, so this closes the function: a
    # line after it would be unreachable, and `resolve_reference` ends the same way.
    raise_invalid_input(WorkboardError.AMBIGUOUS_REFERENCE.value)


__all__ = ["has_accepted_connection", "resolve_connected_user"]

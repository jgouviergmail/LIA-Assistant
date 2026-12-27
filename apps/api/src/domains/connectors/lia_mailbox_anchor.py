"""Where the sweep of LIA's own mailbox reads from (spec 2026-12-23).

The position is the mailbox's history id and the instant it was read, two keys of the
connector's metadata. The connection writes the first one; from then on a sweep alone
moves it, and only FORWARD from the position it started reading at: the move is ONE
statement, the two keys merged into the stored JSONB by PostgreSQL (``||``), conditioned
on the stored position still being the one the reader holds. A sweep that lost a race, or
whose mailbox was reconnected meanwhile, writes nothing — and no other key of the
metadata is ever recomputed from a dict loaded earlier (ADR-304). The row's
``updated_at`` does not move with it: a cursor is not a change of the connection.

A position is whole or it is none: an id without its instant, or an instant with no zone,
is no position, so a reader never starts from half of one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain
from uuid import UUID

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_LIA_MAILBOX_HISTORY_AT, FIELD_LIA_MAILBOX_HISTORY_ID
from src.domains.connectors.models import Connector
from src.domains.users.models import User


@dataclass(frozen=True, slots=True)
class MailboxAnchor:
    """A position in the mailbox's history.

    Attributes:
        history_id: The provider's history id the next read starts after.
        anchored_at: When the mailbox stood at that id (UTC): the floor of the bounded
            listing a reader falls back on when the provider no longer keeps the id.
    """

    history_id: str
    anchored_at: datetime


def anchor_metadata(anchor: MailboxAnchor) -> dict[str, str]:
    """The metadata keys a position is stored under: the ONE writer of their form.

    Args:
        anchor: The position.

    Returns:
        The two keys, the instant as ISO 8601 with its zone — what :func:`anchor_of` reads.
    """
    return {
        FIELD_LIA_MAILBOX_HISTORY_ID: anchor.history_id,
        FIELD_LIA_MAILBOX_HISTORY_AT: anchor.anchored_at.isoformat(),
    }


def anchor_of(metadata: Mapping[str, object] | None) -> MailboxAnchor | None:
    """Read the position a connector's metadata holds.

    Args:
        metadata: The connector's metadata, as stored.

    Returns:
        The position, or None when the metadata holds no whole, readable one.
    """
    if not metadata:
        return None
    history_id = metadata.get(FIELD_LIA_MAILBOX_HISTORY_ID)
    stamped = metadata.get(FIELD_LIA_MAILBOX_HISTORY_AT)
    if not isinstance(history_id, str) or not history_id or not isinstance(stamped, str):
        return None
    try:
        anchored_at = datetime.fromisoformat(stamped)
    except ValueError:
        return None
    if anchored_at.tzinfo is None:
        return None
    return MailboxAnchor(history_id=history_id, anchored_at=anchored_at.astimezone(UTC))


async def hold_connection(db: AsyncSession, user_id: UUID, connector_id: UUID) -> bool:
    """Hold an account's mailbox connection for the caller's transaction; False when gone.

    A row is added for a mailbox — what a sweep read, a send that is claimed — only while
    its connection still exists: the rows belong to it. Two rows are taken, in the order
    the unlink and the account's deletion take them — the account's, then the
    connection's. Taken the other way round, the account would be reached later, through
    the foreign key of the rows written, and wait for an unlink that waits for the
    connection.

    Both locks are the one a foreign key takes on the row it names (``FOR KEY SHARE``):
    nothing may delete either row, or take it for itself, while they are held, and nothing
    else waits for them — the position's own move and a token's renewal write the
    connector beside it. An unlink waits for these rows and removes them with the rest, or
    it is waited for and the connector is found gone.

    Args:
        db: The caller's session; the locks last until its commit.
        user_id: The account the mailbox belongs to.
        connector_id: The mailbox's connector.

    Returns:
        Whether that account's connector still exists.
    """
    await db.execute(
        select(User.id).where(User.id == user_id).with_for_update(read=True, key_share=True)
    )
    held = await db.scalar(
        select(Connector.id)
        .where(Connector.id == connector_id, Connector.user_id == user_id)
        .with_for_update(read=True, key_share=True)
    )
    return held is not None


async def advance_anchor(
    db: AsyncSession, connector_id: UUID, *, expected: str, to: MailboxAnchor
) -> bool:
    """Move a mailbox's position, if it still stands where the reader started.

    Args:
        db: The caller's session; the caller commits.
        connector_id: The mailbox's connector.
        expected: The history id the reader started from.
        to: The position it read up to.

    Returns:
        Whether the position moved (False: another reader moved it, the mailbox was
        reconnected, or the connector is gone — nothing written).
    """
    result = await db.execute(
        update(Connector)
        .where(
            Connector.id == connector_id,
            Connector.connector_metadata[FIELD_LIA_MAILBOX_HISTORY_ID].astext == expected,
        )
        .values(
            connector_metadata=Connector.connector_metadata.op("||")(
                func.jsonb_build_object(*chain.from_iterable(anchor_metadata(to).items()))
            ),
            # A reader's cursor is no change of the connection: the instant a removal
            # the person confirms is compared with stays what it was.
            updated_at=Connector.updated_at,
        )
    )
    return isinstance(result, CursorResult) and result.rowcount == 1


__all__ = ["MailboxAnchor", "advance_anchor", "anchor_metadata", "anchor_of", "hold_connection"]

"""What the settings read of the mailbox the person connected for LIA (spec 2026-12-23).

Read from the connector's own row — its status, the address its account stated and what
the connection recorded — and from the mailbox's ledger, as ONE exact aggregate of what
arrived (ADR-185). No provider call: a screen load costs Google nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_LIA_MAILBOX_IDENTITY_CHECK, FIELD_OAUTH_ACCOUNT_EMAIL
from src.domains.connectors.lia_mailbox_connection import (
    IDENTITY_CHECK_CLEAR,
    IDENTITY_CHECK_UNKNOWN,
)
from src.domains.connectors.models import ConnectorStatus, ConnectorType
from src.domains.connectors.repository import ConnectorRepository
from src.domains.lia_mailbox.authorship import UNPROVEN_REASONS
from src.domains.lia_mailbox.models import ReceivedStatus
from src.domains.lia_mailbox.repository import LiaMailboxMessageRepository
from src.domains.lia_mailbox.schemas import (
    IdentityCheck,
    LiaMailboxCounts,
    LiaMailboxView,
    MailboxState,
)

#: A row in any other status (revoked with its type by an administrator, removed with
#: the account) is one the person can only connect again.
_STATES: Final[dict[ConnectorStatus, MailboxState]] = {
    ConnectorStatus.ACTIVE: "active",
    ConnectorStatus.ERROR: "error",
}
_ABSENT: Final = LiaMailboxView(state="absent", address=None, identity_check=None)


#: The statuses of an e-mail LIA replied to: with an answer, or with a question.
_REPLIED: Final = frozenset({ReceivedStatus.ANSWERED, ReceivedStatus.ASKED})
#: Why an e-mail that named the person's address was set aside all the same.
_UNPROVEN: Final = frozenset(reason.value for reason in UNPROVEN_REASONS)


def _counts(held: Mapping[tuple[ReceivedStatus, str | None], int]) -> LiaMailboxCounts:
    """The card's four counts, from the ledger's one exact aggregate."""
    set_aside = {
        reason: count
        for (status, reason), count in held.items()
        if status is ReceivedStatus.DISCARDED
    }
    return LiaMailboxCounts(
        received=sum(held.values()),
        answered=sum(count for (status, _), count in held.items() if status in _REPLIED),
        set_aside=sum(set_aside.values()),
        unproven=sum(count for reason, count in set_aside.items() if reason in _UNPROVEN),
    )


def _identity_check(stored: object) -> IdentityCheck | None:
    """The check the connection recorded, in the closed vocabulary the page reads."""
    if stored == IDENTITY_CHECK_CLEAR:
        return "clear"
    if stored == IDENTITY_CHECK_UNKNOWN:
        return "unknown"
    return None


async def read_mailbox_view(db: AsyncSession, user_id: UUID) -> LiaMailboxView:
    """The state of the account's mailbox for LIA.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        The mailbox as the settings show it; ``absent`` when none is connected.
    """
    connector = await ConnectorRepository(db).get_by_user_and_type(
        user_id, ConnectorType.GOOGLE_LIA_MAILBOX
    )
    state = _STATES.get(connector.status) if connector is not None else None
    if connector is None or state is None:
        return _ABSENT
    metadata = connector.connector_metadata or {}
    address = metadata.get(FIELD_OAUTH_ACCOUNT_EMAIL)
    return LiaMailboxView(
        state=state,
        address=str(address) if address else None,
        identity_check=_identity_check(metadata.get(FIELD_LIA_MAILBOX_IDENTITY_CHECK)),
        counts=_counts(await LiaMailboxMessageRepository(db).status_counts(user_id)),
    )

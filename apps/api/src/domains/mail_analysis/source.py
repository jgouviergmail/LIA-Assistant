"""Which mailbox a row belongs to: the provider, and the account its client read — one door.

A row is shown and acted on only through a client of the SAME mailbox: the connector type and
the opaque binding of the credentials that read it (``core.content_source``, the cards' own
proof of source). A mailbox switched — another provider, or another account of the same one —
never sees the rows of the first; a reconnection of the same account keeps them (a grant is
unique on the provider's subject, an Apple mailbox on its id).

The mailbox is opened through :func:`opening`, which names the one refusal the connectors' door
raises instead of naming: a grant the provider revoked, met when the token is freshened.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Final

from src.core.content_source import content_source_binding
from src.core.exceptions import ConnectorTokenExpiredError
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.models import ConnectorType

#: The functional category of the person's mailbox (``CONNECTOR_FUNCTIONAL_CATEGORIES``): what
#: the read of the inbox and the analysis of its mails both open.
MAILBOX_CATEGORY: Final = "email"


@dataclass(frozen=True, slots=True)
class MailSource:
    """One mailbox: its provider and the opaque binding of the account read.

    Attributes:
        provider: The connector type that answered.
        binding: ``content_source_binding`` of its client ("" when it names none).
    """

    provider: ConnectorType
    binding: str


def source_of(opened: ActiveClient) -> MailSource:
    """The mailbox an opened client reads."""
    return MailSource(provider=opened.connector_type, binding=content_source_binding(opened.client))


@asynccontextmanager
async def opening(
    door: AbstractAsyncContextManager[ActiveClient | ClientUnavailable],
) -> AsyncIterator[ActiveClient | ClientUnavailable]:
    """The person's mailbox through the connectors' door, a grant revoked at its threshold named.

    The door freshens the token before any client exists and RAISES when the provider revoked
    the grant. Measured 2026-11-25 (Google answered ``invalid_grant``): the analysis' read let
    it through, the sweep filed a defect with its trace and the read's claim stayed held. It is
    « your connection expired », which the door's own vocabulary already says.

    Args:
        door: ``open_active_client(MAILBOX_CATEGORY, …)``, not entered yet.

    Yields:
        What the door yields, or ``NO_CREDENTIALS`` for a grant revoked at the opening. Any
        other failure of the opening, and every failure of the work done inside, is the
        caller's.
    """
    async with AsyncExitStack() as stack:
        try:
            opened = await stack.enter_async_context(door)
        except ConnectorTokenExpiredError:
            opened = ClientUnavailable.NO_CREDENTIALS
        yield opened

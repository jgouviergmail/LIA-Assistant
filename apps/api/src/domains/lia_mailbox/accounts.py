"""Whose mailbox LIA sweeps, and what an account's mailbox is to others (spec 2026-12-23).

The sweep's directory reads the connector's own row: a mailbox is swept only while its
connector is active — one in error waits for its reconnection, one revoked or switched
off is no mailbox at all. With it comes the account's VERIFIED address, read through its
one door (``users.verified_address``): the only address a message is judged against, and
an account that has none is answered by nobody.

A mailbox handed to a sweep is whole: its position and its owner's address are known. One
that is not says WHY (:class:`NotSwept`), never a half-filled record a reader must check.

Two narrower readings serve the rest of the application: whether a notification may
leave by e-mail (:func:`email_channel_available`: the capability offered, the mailbox
active), and which address is LIA's in the person's own mailbox
(:func:`read_lia_addresses`, the reader of ``shared/lia_own_mail``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.field_names import FIELD_OAUTH_ACCOUNT_EMAIL
from src.domains.connectors.lia_mailbox_anchor import MailboxAnchor, anchor_of
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.lia_mailbox.capability import mailbox_offered
from src.domains.shared.lia_own_mail import (
    install_lia_address_reader,
    lia_address_reader_is_installed,
)
from src.domains.users.verified_address import verified_address_of
from src.infrastructure.database.session import get_db_context
from src.infrastructure.startup.errors import StartupCompletenessError

__all__ = [
    "NotSwept",
    "SweptMailbox",
    "email_channel_available",
    "has_active_mailbox",
    "install_lia_address_port",
    "mailbox_addresses",
    "mailbox_of",
    "read_lia_addresses",
    "swept_accounts",
]


class NotSwept(StrEnum):
    """Why an account's mailbox for LIA is not swept."""

    NO_MAILBOX = "no_mailbox"
    """No connector, or one that is not active."""
    UNVERIFIED = "unverified"
    """The account has no verified address: nobody to judge a sender against."""
    NO_POSITION = "no_position"
    """The connector holds no whole, readable position to read from."""


@dataclass(frozen=True, slots=True)
class SweptMailbox:
    """One account's connected mailbox, as a sweep needs it.

    Attributes:
        user_id: The account.
        connector_id: The mailbox's connector.
        anchor: Where its sweep reads from.
        owner_address: The account's verified address.
    """

    user_id: UUID
    connector_id: UUID
    anchor: MailboxAnchor
    owner_address: str


def _active_mailboxes() -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    """What makes a connector a mailbox for LIA that is swept: its type, and being active."""
    return (
        Connector.connector_type == ConnectorType.GOOGLE_LIA_MAILBOX,
        Connector.status == ConnectorStatus.ACTIVE,
    )


async def mailbox_of(db: AsyncSession, user_id: UUID) -> SweptMailbox | NotSwept:
    """The account's mailbox for LIA, when a sweep can read it.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        The mailbox with its position and its owner's address, or why it is not swept.
    """
    connector: Connector | None = await db.scalar(
        select(Connector).where(Connector.user_id == user_id, *_active_mailboxes())
    )
    if connector is None:
        return NotSwept.NO_MAILBOX
    owner_address = await verified_address_of(db, user_id)
    if owner_address is None:
        return NotSwept.UNVERIFIED
    anchor = anchor_of(connector.connector_metadata)
    if anchor is None:
        return NotSwept.NO_POSITION
    return SweptMailbox(
        user_id=user_id, connector_id=connector.id, anchor=anchor, owner_address=owner_address
    )


async def has_active_mailbox(db: AsyncSession, user_id: UUID) -> bool:
    """Whether the account has a mailbox for LIA that is active now.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        True while its connector is active: what LIA can write from.
    """
    found = await db.scalar(
        select(Connector.id).where(Connector.user_id == user_id, *_active_mailboxes())
    )
    return found is not None


async def mailbox_addresses(db: AsyncSession, user_id: UUID) -> frozenset[str]:
    """The address of the account's mailbox for LIA, whatever its connector's state.

    A mailbox waiting for its reconnection wrote the e-mails the person's mailbox still
    holds: its address is LIA's until the connector is removed.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        The address the connection recorded; empty when the account has no such
        mailbox, or none that names a mailbox.
    """
    metadata = await db.scalar(
        select(Connector.connector_metadata).where(
            Connector.user_id == user_id,
            Connector.connector_type == ConnectorType.GOOGLE_LIA_MAILBOX,
        )
    )
    address = (metadata or {}).get(FIELD_OAUTH_ACCOUNT_EMAIL)
    return frozenset({address}) if isinstance(address, str) and address.strip() else frozenset()


async def email_channel_available(db: AsyncSession, user_id: UUID) -> bool:
    """Whether a notification may reach the account by e-mail from LIA's mailbox now.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        True while the capability is offered and the account's mailbox for LIA is active.
    """
    return await mailbox_offered() and await has_active_mailbox(db, user_id)


async def read_lia_addresses(user_id: UUID) -> frozenset[str]:
    """The addresses of the account's mailbox for LIA, on a short session of its own.

    The reader the shared port is given (``shared/lia_own_mail``): a deployment that
    never offers the mailbox reads nothing.

    Args:
        user_id: The account.

    Returns:
        The addresses LIA writes from for this account; empty when it has none.
    """
    if not settings.lia_mailbox_enabled:
        return frozenset()
    async with get_db_context() as db:
        return await mailbox_addresses(db, user_id)


def install_lia_address_port() -> None:
    """Give the shared port this domain's reader, and prove it took it (at startup).

    The listers of the person's mailbox ask ``shared/lia_own_mail`` which address is
    LIA's, and that kernel imports no domain: this one installs itself, explicitly (an
    already-imported module wires nothing, ADR-270).

    Raises:
        StartupCompletenessError: The port holds no reader: every lister would read
            LIA's own e-mails as the person's.
    """
    install_lia_address_reader(read_lia_addresses)
    if not lia_address_reader_is_installed():
        raise StartupCompletenessError(
            "the reader of LIA's own mailbox address is not installed: every mail lister "
            "would read LIA's own e-mails as the person's"
        )


async def swept_accounts(db: AsyncSession) -> list[UUID]:
    """Every account whose mailbox for LIA is connected and active, in one fixed order.

    Args:
        db: The caller's session.

    Returns:
        The accounts, ordered by id.
    """
    found = await db.scalars(
        select(Connector.user_id).where(*_active_mailboxes()).order_by(Connector.user_id)
    )
    return list(found.all())

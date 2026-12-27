"""What leaves with LIA's own mailbox when it is disconnected (spec 2026-12-23, §5; ADR-427).

Three things belong to the connection and to nothing else:

- what the account exchanged through the mailbox — the e-mails that arrived, the e-mails
  LIA sent: removed in the transaction that unlinks the connector, so rows and connector
  leave together or not at all. The discussion keeps what was said, and the mailbox its
  messages, which are the person's to read;
- the sweep's position: it lives in the connector's own metadata and goes with its row;
- the label that names this instance in the mailbox (``mark_instance``), which refuses any
  other instance while it stands. It is removed once the unlink is COMMITTED — a mailbox
  that stays connected never loses its witness — on the token read while the connector
  still existed, with no session held while the provider is asked (ADR-304).

Removing the label is best effort and bounded: the unlink is done, and the person waits on
that click. Once the connector is gone its token cannot be renewed, so an expired one is
not tried; a connector waiting for its reconnection holds a token its provider refused. A
label left refuses the next instance, which is told how to remove it by hand.

``connectors`` cannot import this domain (it is imported by it): the part is OFFERED to
the one unlink through ``shared/connector_unlink``, installed at startup.

Provider calls of one disconnection: the mailbox's labels, then one deletion when this
instance's label is among them.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import LIA_MAILBOX_LABEL_REMOVAL_TIMEOUT_SECONDS
from src.core.exceptions import ValidationError
from src.domains.connectors.clients.google_lia_mailbox_client import GoogleLiaMailboxClient
from src.domains.connectors.errors import ConnectorRevokedError
from src.domains.connectors.lia_mailbox_connection import instance_label
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.oauth_refresh_targets import expires_before
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.service import ConnectorService
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.lia_mailbox.repository import forget_exchanges
from src.domains.shared.connector_unlink import (
    Afterwards,
    offer_unlink_part,
    unlink_part_is_offered,
)
from src.infrastructure.startup.errors import StartupCompletenessError

__all__ = ["install_unlink_part", "leave_mailbox"]

logger = structlog.get_logger(__name__)

_MAILBOX = ConnectorType.GOOGLE_LIA_MAILBOX


def _now() -> datetime:
    """The clock of this step (one seam, so a test pins the instant)."""
    return datetime.now(UTC)


async def leave_mailbox(db: AsyncSession, user_id: UUID) -> Afterwards | None:
    """Remove what an account exchanged through the mailbox, in the unlink's transaction.

    Args:
        db: The unlink's session: nothing is committed here.
        user_id: The account whose mailbox is being disconnected.

    Returns:
        The removal of this instance's label, to run once the unlink is committed; None
        when no token is left to ask the provider with.
    """
    await forget_exchanges(db, user_id)
    credentials = await _usable_credentials(db, user_id)
    if credentials is None:
        return None
    return partial(_remove_instance_label, user_id, credentials)


async def _usable_credentials(db: AsyncSession, user_id: UUID) -> ConnectorCredentials | None:
    """The mailbox's stored token, when the provider can still be asked with it.

    Read on the unlink's session while the connector exists; no provider is asked. A token
    that cannot be read (revoked, undecipherable, another provider's) is a label left,
    never a disconnection refused; a database failure is the unlink's own and is raised.
    """
    try:
        stored = await ConnectorService(db).read_connector_credentials(user_id, _MAILBOX)
    except (ConnectorRevokedError, ValidationError, ValueError) as error:
        _label_left(user_id, type(error).__name__)
        return None
    if stored is None or stored.current is None:
        # No active connector: its provider refused its token, or holds none.
        _label_left(user_id, "no_usable_token")
        return None
    credentials = stored.current.credentials
    if expires_before(credentials.expires_at, _now()):
        # Renewing it needs the connector, which is going.
        _label_left(user_id, "token_expired")
        return None
    return credentials


@asynccontextmanager
async def _unlinked_client(
    user_id: UUID, credentials: ConnectorCredentials
) -> AsyncIterator[GoogleLiaMailboxClient]:
    """The mailbox's client on a token read before its connector went. Holds no session."""
    client = GoogleLiaMailboxClient(user_id, credentials, DetachedConnectorService())
    try:
        yield client
    finally:
        await client.close()


async def _remove_instance_label(user_id: UUID, credentials: ConnectorCredentials) -> None:
    """Remove this instance's label from a mailbox that was just unlinked. Never raises.

    Args:
        user_id: The account the mailbox was connected for.
        credentials: The token read while its connector existed.
    """
    own = instance_label().casefold()
    try:
        async with asyncio.timeout(LIA_MAILBOX_LABEL_REMOVAL_TIMEOUT_SECONDS):
            async with _unlinked_client(user_id, credentials) as client:
                # Past any cache: nothing of a mailbox that is leaving is to be kept.
                labels = await client.list_labels(use_cache=False)
                for label_id, name in labels.items():
                    if name.casefold() == own:
                        await client.delete_label(label_id)
    except Exception as error:  # noqa: BLE001 — the unlink is done: a label left is said
        _label_left(user_id, type(error).__name__)


def _label_left(user_id: UUID, reason: str) -> None:
    """Say this instance's label stays in a mailbox it no longer sweeps, and why."""
    logger.warning("lia_mailbox_instance_label_left", user_id=str(user_id), reason=reason)


def install_unlink_part() -> None:
    """Offer this domain's part of the mailbox's unlink, and prove it was taken (at startup).

    Raises:
        StartupCompletenessError: No part is offered: a disconnected mailbox would keep
            its rows, and its label would refuse every other instance.
    """
    offer_unlink_part(_MAILBOX.value, leave_mailbox)
    if not unlink_part_is_offered(_MAILBOX.value):
        raise StartupCompletenessError(
            "what leaves with LIA's own mailbox is not offered to the unlink: a disconnected "
            "mailbox would keep what it exchanged and the label naming this instance"
        )

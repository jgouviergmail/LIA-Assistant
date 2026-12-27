"""Committed accounts, each with a mailbox for LIA the REAL Gmail client reads.

Shared by the integration tests of LIA's own mailbox (the sweep, the send door, the
answers): the ledger and the connector are real rows, the provider is an in-memory mailbox
behind the client's own transport (``tests/helpers/gmail_mailbox``). A test module installs
:meth:`Bench.door` in place of the door its code under test opens clients through.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.field_names import (
    FIELD_LIA_MAILBOX_HISTORY_AT,
    FIELD_LIA_MAILBOX_HISTORY_ID,
    FIELD_OAUTH_ACCOUNT_EMAIL,
)
from src.core.security import encrypt_data
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.lia_mailbox_anchor import anchor_of
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.lia_mailbox.models import LiaMailboxMessage, LiaMailboxSent
from src.domains.users.models import User
from tests.helpers.gmail_mailbox import GmailMailbox, Headers, MailboxFile, OpenMailbox
from tests.helpers.lia_mailbox_headers import from_someone_else

CONNECTED_AT = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)

Door = Callable[
    [ConnectorType, UUID], AbstractAsyncContextManager[ActiveClient | ClientUnavailable]
]


def at(minutes: int) -> datetime:
    """An instant ``minutes`` after the mailboxes were connected."""
    return CONNECTED_AT + timedelta(minutes=minutes)


@dataclass
class Bench:
    """Committed accounts, each with a connected mailbox the real client reads."""

    engine: AsyncEngine
    registry: list[UUID]
    mailboxes: dict[UUID, GmailMailbox] = field(default_factory=dict)
    addresses: dict[UUID, str] = field(default_factory=dict)
    arrived: int = 0

    async def connect(self, *, verified: bool = True) -> UUID:
        """Commit an account and its mailbox for LIA, swept from the mailbox's position."""
        user_id = uuid4()
        address = f"paul-{user_id.hex}@example.org"
        mailbox = GmailMailbox(address=f"lia-{user_id.hex}@example.org")
        async with AsyncSession(self.engine) as db:
            db.add(
                User(
                    id=user_id,
                    email=address,
                    full_name="Fictional account owner",
                    is_active=True,
                    is_verified=verified,
                    timezone="UTC",
                )
            )
            await db.flush()
            self.registry.append(user_id)
            db.add(
                Connector(
                    user_id=user_id,
                    connector_type=ConnectorType.GOOGLE_LIA_MAILBOX,
                    status=ConnectorStatus.ACTIVE,
                    scopes=[],
                    credentials_encrypted=encrypt_data(
                        ConnectorCredentials(access_token="a", refresh_token="r").model_dump_json()
                    ),
                    connector_metadata={
                        FIELD_LIA_MAILBOX_HISTORY_ID: mailbox.history_id,
                        FIELD_LIA_MAILBOX_HISTORY_AT: CONNECTED_AT.isoformat(),
                        FIELD_OAUTH_ACCOUNT_EMAIL: mailbox.address,
                    },
                )
            )
            await db.commit()
        self.mailboxes[user_id] = mailbox
        self.addresses[user_id] = address
        return user_id

    def door(self) -> Door:
        """The door clients are opened through: the REAL client, on the account's mailbox."""

        @asynccontextmanager
        async def opened(
            connector_type: ConnectorType, user_id: UUID
        ) -> AsyncIterator[ActiveClient | ClientUnavailable]:
            assert connector_type is ConnectorType.GOOGLE_LIA_MAILBOX
            mailbox = self.mailboxes.get(user_id)
            if mailbox is None:
                yield ClientUnavailable.NO_CONNECTOR
                return
            async with OpenMailbox(mailbox, user_id, DetachedConnectorService()) as client:
                yield ActiveClient(
                    client=client, connector_type=connector_type, preferred_name=None
                )

        return opened

    def _arrives(
        self,
        user_id: UUID,
        message_id: str,
        headers: Headers,
        body: str = "",
        files: Sequence[MailboxFile] = (),
    ) -> None:
        """File one more arrival, a minute after the one before."""
        self.arrived += 1
        self.mailboxes[user_id].receive(
            message_id, headers, at=at(self.arrived), body=body, files=files
        )

    def person_writes(
        self,
        user_id: UUID,
        message_id: str,
        *extra: tuple[str, str],
        body: str = "",
        subject: str = "Courses",
        files: Sequence[MailboxFile] = (),
    ) -> None:
        """An e-mail of the person's arrives in their mailbox for LIA.

        Its own ``Message-ID`` is ``<{message_id}@mail.example.org>``.
        """
        headers = from_someone_else(
            self.addresses[user_id],
            extra=extra,
            subject=subject,
            message_id=f"<{message_id}@mail.example.org>",
        )
        self._arrives(user_id, message_id, headers, body, files)

    def stranger_writes(self, user_id: UUID, message_id: str) -> None:
        """An authenticated e-mail from somebody else arrives."""
        self._arrives(user_id, message_id, from_someone_else())

    async def rows(self, user_id: UUID) -> dict[str, LiaMailboxMessage]:
        """The account's received rows, by the provider's message id."""
        async with AsyncSession(self.engine) as db:
            found = await db.scalars(
                select(LiaMailboxMessage).where(LiaMailboxMessage.user_id == user_id)
            )
            return {row.gmail_message_id: row for row in found.all()}

    async def sent_rows(self, user_id: UUID) -> list[LiaMailboxSent]:
        """The account's sent rows, oldest first."""
        async with AsyncSession(self.engine) as db:
            found = await db.scalars(
                select(LiaMailboxSent)
                .where(LiaMailboxSent.user_id == user_id)
                .order_by(LiaMailboxSent.created_at, LiaMailboxSent.id)
            )
            return list(found.all())

    async def connector(self, user_id: UUID) -> Connector:
        """The account's mailbox connector, as stored now."""
        async with AsyncSession(self.engine) as db:
            row = await db.scalar(select(Connector).where(Connector.user_id == user_id))
        assert row is not None
        return row

    async def position(self, user_id: UUID) -> str:
        """The history id the account's sweep stands at."""
        anchor = anchor_of((await self.connector(user_id)).connector_metadata)
        assert anchor is not None
        return anchor.history_id


__all__ = ["CONNECTED_AT", "Bench", "Door", "at"]

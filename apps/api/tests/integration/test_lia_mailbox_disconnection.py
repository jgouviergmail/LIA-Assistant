"""Real PostgreSQL transitions of disconnecting LIA's own mailbox (spec 2026-12-23, §5).

What a pure test cannot say: what the account exchanged through the mailbox leaves in the
transaction that unlinks its connector — together or not at all —, another account's rows
and the person's other services are left alone, and the label that names this instance in
the mailbox goes once that transaction is committed, never before. The connector is the
one the real activation stores (a grant of its own); the provider is the in-memory mailbox
behind the real client's own transport.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import GOOGLE_GMAIL_SCOPES
from src.core.oauth.flow_handler import OAuthTokenResponse
from src.core.security import encrypt_data
from src.domains.connectors import removal_commands
from src.domains.connectors.lia_mailbox_anchor import anchor_of
from src.domains.connectors.lia_mailbox_connection import (
    MailboxObservation,
    activate_lia_mailbox,
    instance_label,
)
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType, OAuthGrant
from src.domains.connectors.oauth_identity import ProviderIdentity
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.service import ConnectorService
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.lia_mailbox import disconnection
from src.domains.lia_mailbox.models import (
    LiaMailboxMessage,
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
)
from src.domains.lia_mailbox.repository import (
    LiaMailboxMessageRepository,
    LiaMailboxSentRepository,
)
from src.domains.shared import connector_unlink
from src.domains.users.models import User
from tests.helpers.gmail_mailbox import GmailMailbox, OpenMailbox

pytestmark = pytest.mark.integration

CLIENT_ID = "client-of-the-instance"
LIA = ProviderIdentity(subject="google-subject-of-lia", email="lia.of.someone@gmail.com")
MAILBOX = ConnectorType.GOOGLE_LIA_MAILBOX
NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
OTHER_INSTANCE = "lia-instance/another.example.org"


@pytest.fixture(autouse=True)
def the_part_is_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The domain's part of the unlink, installed as the boot installs it."""
    monkeypatch.setattr(connector_unlink, "_parts", connector_unlink._NOBODY)
    disconnection.install_unlink_part()


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> GmailMailbox:
    """LIA's mailbox at the provider, read by the REAL client once its connector is gone."""
    box = GmailMailbox(address="lia.of.someone@gmail.com")
    box.add_label("Factures")
    box.add_label(instance_label())
    box.add_label(OTHER_INSTANCE)

    def opened(user_id: UUID, credentials: ConnectorCredentials) -> OpenMailbox:
        return OpenMailbox(box, user_id, DetachedConnectorService())

    monkeypatch.setattr(disconnection, "_unlinked_client", opened)
    return box


async def _connected(db: AsyncSession, user: User) -> Connector:
    """The mailbox as the real activation stores it: active, on a grant of its own."""
    user.is_verified = True
    await db.flush()
    return await activate_lia_mailbox(
        db,
        user.id,
        LIA,
        OAuthTokenResponse(
            access_token="access-1",
            refresh_token="refresh-1",
            expires_in=3599,
            scope=" ".join(GOOGLE_GMAIL_SCOPES),
        ),
        CLIENT_ID,
        observation=MailboxObservation(
            address="lia.of.someone@gmail.com",
            messages_total=0,
            history_id="1000",
            other_instance_marker=False,
            has_own_marker=False,
        ),
        owner_gmail=None,
        acknowledged=False,
    )


async def _exchanged(db: AsyncSession, user_id: UUID) -> None:
    """File what an account exchanged: an e-mail LIA sent, its reply, an e-mail set aside."""
    sent_id = await LiaMailboxSentRepository(db).claim(
        user_id, kind=SentKind.QUESTION, rfc_message_id=f"<q-{user_id.hex}@example.org>", now=NOW
    )
    received = LiaMailboxMessageRepository(db)
    await received.record_received(
        user_id,
        gmail_message_id="reply",
        gmail_thread_id="thread-1",
        received_at=NOW,
        status=ReceivedStatus.PENDING,
        now=NOW,
        answers_sent_id=sent_id,
    )
    await received.record_received(
        user_id,
        gmail_message_id="stranger",
        gmail_thread_id="thread-2",
        received_at=NOW,
        status=ReceivedStatus.DISCARDED,
        now=NOW,
        reason="not_owner_address",
    )
    await db.commit()


async def _kept(db: AsyncSession, user_id: UUID) -> tuple[int, int]:
    """How many received and sent rows an account still has."""
    received = await db.scalar(
        select(func.count())
        .select_from(LiaMailboxMessage)
        .where(LiaMailboxMessage.user_id == user_id)
    )
    sent = await db.scalar(
        select(func.count()).select_from(LiaMailboxSent).where(LiaMailboxSent.user_id == user_id)
    )
    return int(received or 0), int(sent or 0)


async def _mailbox_connector(db: AsyncSession, user_id: UUID) -> Connector | None:
    found: Connector | None = await db.scalar(
        select(Connector).where(Connector.user_id == user_id, Connector.connector_type == MAILBOX)
    )
    return found


async def _someone_else(db: AsyncSession) -> UUID:
    """Another account, with rows of its own."""
    other = User(
        id=uuid4(),
        email=f"other-{uuid4().hex}@example.org",
        full_name="Another fictional account",
        is_active=True,
        is_verified=True,
        timezone="UTC",
    )
    db.add(other)
    await db.flush()
    await _exchanged(db, other.id)
    return other.id


# --- what leaves in the unlink's transaction -------------------------------------------------


async def test_disconnecting_the_mailbox_removes_what_it_exchanged_with_its_connector(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox
) -> None:
    connector = await _connected(async_session, test_user)
    user_id, grant_id = test_user.id, connector.oauth_grant_id
    assert anchor_of(connector.connector_metadata) is not None
    await _exchanged(async_session, user_id)
    other = await _someone_else(async_session)
    assert await _kept(async_session, user_id) == (2, 1)

    await ConnectorService(async_session).delete_connector(user_id, connector.id)

    assert await _kept(async_session, user_id) == (0, 0)
    # The connector, the position it kept, and the grant nobody else used.
    assert await _mailbox_connector(async_session, user_id) is None
    assert await async_session.get(OAuthGrant, grant_id) is None
    # Another account's exchanges are its own.
    assert await _kept(async_session, other) == (2, 1)


async def test_the_rows_and_the_connector_leave_together_or_not_at_all(
    async_session: AsyncSession,
    test_user: User,
    mailbox: GmailMailbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connector = await _connected(async_session, test_user)
    user_id, connector_id = test_user.id, connector.id
    await _exchanged(async_session, user_id)

    async def breaks(*_: Any, **__: Any) -> None:
        raise RuntimeError("the connector's row could not be deleted")

    monkeypatch.setattr(removal_commands, "delete_shared_connector", breaks)

    with pytest.raises(RuntimeError):
        await ConnectorService(async_session).delete_connector(user_id, connector_id)
    await async_session.rollback()

    # The rows were removed in the transaction that failed: they are back with it.
    assert await _kept(async_session, user_id) == (2, 1)
    assert await _mailbox_connector(async_session, user_id) is not None
    # And a mailbox that stays connected keeps its witness: its provider was asked nothing.
    assert mailbox.requests == []
    assert instance_label() in mailbox.labels.values()


async def test_disconnecting_another_service_leaves_the_mailbox_s_exchanges(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox
) -> None:
    await _connected(async_session, test_user)
    user_id = test_user.id
    await _exchanged(async_session, user_id)
    encrypted = encrypt_data(
        ConnectorCredentials(access_token="own", refresh_token="own-r").model_dump_json()
    )
    grant = OAuthGrant(
        user_id=user_id,
        provider="google",
        client_id=CLIENT_ID,
        subject="google-subject-of-the-person",
        email="someone@gmail.com",
        scopes=list(GOOGLE_GMAIL_SCOPES),
        credentials_encrypted=encrypted,
    )
    async_session.add(grant)
    await async_session.flush()
    own = Connector(
        user_id=user_id,
        connector_type=ConnectorType.GOOGLE_GMAIL,
        status=ConnectorStatus.ACTIVE,
        scopes=list(GOOGLE_GMAIL_SCOPES),
        credentials_encrypted=encrypted,
        oauth_grant_id=grant.id,
    )
    async_session.add(own)
    await async_session.commit()

    await ConnectorService(async_session).delete_connector(user_id, own.id)

    assert await _kept(async_session, user_id) == (2, 1)
    assert await _mailbox_connector(async_session, user_id) is not None
    assert mailbox.requests == []


async def test_what_a_part_does_afterwards_never_undoes_the_unlink(
    async_session: AsyncSession,
    test_user: User,
    mailbox: GmailMailbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The unlink is committed when a part's second moment runs: a defect there is logged."""
    connector = await _connected(async_session, test_user)
    user_id = test_user.id
    await _exchanged(async_session, user_id)
    ran: list[UUID] = []

    async def breaks() -> None:
        ran.append(user_id)
        raise RuntimeError("a defect once the unlink is committed")

    async def part(db: AsyncSession, account: UUID) -> Any:
        await disconnection.forget_exchanges(db, account)
        return breaks

    connector_unlink.offer_unlink_part(MAILBOX.value, part)

    await ConnectorService(async_session).delete_connector(user_id, connector.id)

    assert ran == [user_id]
    assert await _kept(async_session, user_id) == (0, 0)
    assert await _mailbox_connector(async_session, user_id) is None


# --- the label that names this instance -----------------------------------------------------


async def test_this_instance_s_label_goes_once_the_mailbox_is_unlinked_and_no_other(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox
) -> None:
    connector = await _connected(async_session, test_user)

    await ConnectorService(async_session).delete_connector(test_user.id, connector.id)

    # Another instance's label is its own to remove; the person's labels are the person's.
    assert sorted(mailbox.labels.values()) == ["Factures", OTHER_INSTANCE]
    assert (mailbox.calls("labels"), mailbox.calls("label_delete")) == (1, 1)


async def test_a_mailbox_that_carries_no_label_of_this_instance_is_asked_to_delete_none(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox
) -> None:
    connector = await _connected(async_session, test_user)
    own = next(key for key, name in mailbox.labels.items() if name == instance_label())
    del mailbox.labels[own]

    await ConnectorService(async_session).delete_connector(test_user.id, connector.id)

    assert mailbox.calls("label_delete") == 0
    assert sorted(mailbox.labels.values()) == ["Factures", OTHER_INSTANCE]


async def test_the_label_is_found_whatever_its_case(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox
) -> None:
    """The guard at connection reads labels without case: so does what removes one."""
    connector = await _connected(async_session, test_user)
    own = next(key for key, name in mailbox.labels.items() if name == instance_label())
    mailbox.labels[own] = instance_label().upper()

    await ConnectorService(async_session).delete_connector(test_user.id, connector.id)

    assert sorted(mailbox.labels.values()) == ["Factures", OTHER_INSTANCE]


@pytest.mark.parametrize("route", ["labels", "label_delete"])
async def test_a_mailbox_its_provider_does_not_serve_is_unlinked_all_the_same(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox, route: str
) -> None:
    connector = await _connected(async_session, test_user)
    user_id = test_user.id
    await _exchanged(async_session, user_id)
    own = next(key for key, name in mailbox.labels.items() if name == instance_label())
    mailbox.fail(route if route == "labels" else f"{route}:{own}", 503, 503, 503, 503)

    # Best effort: the unlink is done, and a label left never fails its answer.
    await ConnectorService(async_session).delete_connector(user_id, connector.id)

    assert await _kept(async_session, user_id) == (0, 0)
    assert await _mailbox_connector(async_session, user_id) is None
    assert instance_label() in mailbox.labels.values()


async def test_a_token_that_expired_asks_the_provider_nothing(
    async_session: AsyncSession,
    test_user: User,
    mailbox: GmailMailbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Once the connector is gone its token cannot be renewed: an expired one is not tried."""
    connector = await _connected(async_session, test_user)
    user_id = test_user.id
    await _exchanged(async_session, user_id)
    grant = await async_session.get(OAuthGrant, connector.oauth_grant_id)
    assert grant is not None
    expired_at = datetime.now(UTC) + timedelta(minutes=30)
    grant.credentials_encrypted = encrypt_data(
        ConnectorCredentials(
            access_token="expired", refresh_token="r", expires_at=expired_at
        ).model_dump_json()
    )
    await async_session.commit()
    monkeypatch.setattr(disconnection, "_now", lambda: expired_at + timedelta(seconds=1))

    await ConnectorService(async_session).delete_connector(user_id, connector.id)

    assert mailbox.requests == []
    assert await _kept(async_session, user_id) == (0, 0)
    assert await _mailbox_connector(async_session, user_id) is None


async def test_a_token_valid_for_one_more_second_is_the_one_the_provider_is_asked_with(
    async_session: AsyncSession,
    test_user: User,
    mailbox: GmailMailbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connector = await _connected(async_session, test_user)
    grant = await async_session.get(OAuthGrant, connector.oauth_grant_id)
    assert grant is not None
    expires_at = datetime.now(UTC) + timedelta(minutes=30)
    grant.credentials_encrypted = encrypt_data(
        ConnectorCredentials(
            access_token="valid", refresh_token="r", expires_at=expires_at
        ).model_dump_json()
    )
    await async_session.commit()
    monkeypatch.setattr(disconnection, "_now", lambda: expires_at - timedelta(seconds=1))

    await ConnectorService(async_session).delete_connector(test_user.id, connector.id)

    assert sorted(mailbox.labels.values()) == ["Factures", OTHER_INSTANCE]


async def test_a_mailbox_waiting_for_its_reconnection_is_unlinked_without_its_provider(
    async_session: AsyncSession, test_user: User, mailbox: GmailMailbox
) -> None:
    """A connector in error holds a token its provider refused: nothing is tried with it."""
    connector = await _connected(async_session, test_user)
    user_id = test_user.id
    await _exchanged(async_session, user_id)
    connector.status = ConnectorStatus.ERROR
    await async_session.commit()

    await ConnectorService(async_session).delete_connector(user_id, connector.id)

    assert mailbox.requests == []
    assert await _kept(async_session, user_id) == (0, 0)
    assert await _mailbox_connector(async_session, user_id) is None

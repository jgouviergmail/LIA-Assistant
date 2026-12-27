"""Real PostgreSQL transitions of connecting LIA's own mailbox.

What is proven here is what a pure test cannot say: the mailbox gets a grant of its own
beside the person's, the person's mail connector is left as it was, a refusal stores
nothing, a reconnection keeps the position the mailbox is read from, and the Google
account that is LIA's never becomes the account of one of the person's own services.
"""

from __future__ import annotations

from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import src.domains.connectors.oauth_bulk_service as bulk_module
from src.core.config import settings
from src.core.constants import GOOGLE_CALENDAR_SCOPES, GOOGLE_GMAIL_SCOPES
from src.core.exceptions import AuthorizationError
from src.core.field_names import (
    FIELD_LIA_MAILBOX_HISTORY_AT,
    FIELD_LIA_MAILBOX_HISTORY_ID,
    FIELD_LIA_MAILBOX_IDENTITY_CHECK,
    FIELD_OAUTH_ACCOUNT_EMAIL,
)
from src.core.oauth.exceptions import OAuthStateValidationError
from src.core.oauth.flow_handler import OAuthFlowHandler, OAuthTokenResponse
from src.core.security import decrypt_data, encrypt_data
from src.domains.connectors.lia_mailbox_anchor import anchor_of
from src.domains.connectors.lia_mailbox_connection import (
    ConnectionRefusal,
    ConnectionRefused,
    MailboxObservation,
    OwnerGmail,
    activate_lia_mailbox,
)
from src.domains.connectors.models import (
    Connector,
    ConnectorGlobalConfig,
    ConnectorStatus,
    ConnectorType,
    OAuthGrant,
)
from src.domains.connectors.oauth_bulk import plan_connection
from src.domains.connectors.oauth_bulk_router import bulk_oauth_callback
from src.domains.connectors.oauth_bulk_service import AssistantAccountError, BulkOAuthService
from src.domains.connectors.oauth_identity import ProviderIdentity
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.lia_mailbox.schemas import LiaMailboxCounts, LiaMailboxView
from src.domains.lia_mailbox.view import read_mailbox_view
from src.domains.users.models import User

pytestmark = pytest.mark.integration

CLIENT_ID = "client-of-the-instance"
LIA = ProviderIdentity(subject="google-subject-of-lia", email="lia.of.someone@gmail.com")
THEIR_GMAIL = OwnerGmail(primary="someone@gmail.com", aliases=frozenset())
MAILBOX = ConnectorType.GOOGLE_LIA_MAILBOX


def _tokens(access: str = "access-1", scopes: str | None = None) -> OAuthTokenResponse:
    return OAuthTokenResponse(
        access_token=access,
        refresh_token=f"refresh-of-{access}",
        expires_in=3599,
        scope=" ".join(GOOGLE_GMAIL_SCOPES) if scopes is None else scopes,
    )


def _observation(history_id: str = "1000", messages_total: int = 2) -> MailboxObservation:
    return MailboxObservation(
        address="lia.of.someone@gmail.com",
        messages_total=messages_total,
        history_id=history_id,
        other_instance_marker=False,
        has_own_marker=False,
    )


async def _verified(db: AsyncSession, user: User, *, verified: bool = True) -> UUID:
    """Set whether the account's address is verified; its id, read before any rollback."""
    user.is_verified = verified
    await db.flush()
    return user.id


async def _own_gmail(db: AsyncSession, user: User) -> Connector:
    """The person's own Gmail, active, on a grant of their own Google account."""
    encrypted = encrypt_data(
        ConnectorCredentials(access_token="own", refresh_token="own-r").model_dump_json()
    )
    grant = OAuthGrant(
        user_id=user.id,
        provider="google",
        client_id=CLIENT_ID,
        subject="google-subject-of-the-person",
        email="someone@gmail.com",
        scopes=list(GOOGLE_GMAIL_SCOPES),
        credentials_encrypted=encrypted,
    )
    db.add(grant)
    await db.flush()
    connector = Connector(
        user_id=user.id,
        connector_type=ConnectorType.GOOGLE_GMAIL,
        status=ConnectorStatus.ACTIVE,
        scopes=list(GOOGLE_GMAIL_SCOPES),
        credentials_encrypted=encrypted,
        oauth_grant_id=grant.id,
    )
    db.add(connector)
    await db.flush()
    return connector


async def _mailbox_rows(db: AsyncSession, user_id: UUID) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(Connector)
            .where(Connector.user_id == user_id, Connector.connector_type == MAILBOX)
        )
        or 0
    )


async def _connected(db: AsyncSession, user_id: UUID, history_id: str = "1000") -> Connector:
    return await activate_lia_mailbox(
        db,
        user_id,
        LIA,
        _tokens("access-1"),
        CLIENT_ID,
        observation=_observation(history_id=history_id),
        owner_gmail=None,
        acknowledged=False,
    )


# --- the activation ---------------------------------------------------------------


async def test_a_first_connection_gets_a_grant_of_its_own_and_its_history_position(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    own = await _own_gmail(async_session, test_user)

    connector = await activate_lia_mailbox(
        async_session,
        user_id,
        LIA,
        _tokens(),
        CLIENT_ID,
        observation=_observation(history_id="1000"),
        owner_gmail=THEIR_GMAIL,
        acknowledged=False,
    )

    assert connector.connector_type is MAILBOX
    assert connector.status is ConnectorStatus.ACTIVE
    grant = await async_session.get(OAuthGrant, connector.oauth_grant_id)
    assert grant is not None and grant.subject == LIA.subject
    assert grant.id != own.oauth_grant_id
    metadata = connector.connector_metadata or {}
    assert metadata[FIELD_OAUTH_ACCOUNT_EMAIL] == "lia.of.someone@gmail.com"
    assert metadata[FIELD_LIA_MAILBOX_HISTORY_ID] == "1000"
    assert metadata[FIELD_LIA_MAILBOX_HISTORY_AT]
    assert metadata[FIELD_LIA_MAILBOX_IDENTITY_CHECK] == "clear"
    stored = ConnectorCredentials.model_validate_json(decrypt_data(grant.credentials_encrypted))
    assert stored.access_token == "access-1" and stored.refresh_token == "refresh-of-access-1"
    # The person's own mailbox is exactly as it was: no category, no conflict.
    await async_session.refresh(own)
    assert own.status is ConnectorStatus.ACTIVE


async def test_an_unread_gmail_is_stored_as_unknown(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)

    connector = await _connected(async_session, user_id)

    assert (connector.connector_metadata or {})[FIELD_LIA_MAILBOX_IDENTITY_CHECK] == "unknown"


async def test_a_refusal_stores_nothing(async_session: AsyncSession, test_user: User) -> None:
    # The account's address is not verified: whoever opened it with someone else's
    # address must never aim LIA's e-mails at that someone.
    user_id = await _verified(async_session, test_user, verified=False)
    with pytest.raises(ConnectionRefused) as refused:
        await _connected(async_session, user_id)
    await async_session.rollback()

    assert refused.value.refusal is ConnectionRefusal.OWNER_ADDRESS_UNVERIFIED
    assert await _mailbox_rows(async_session, user_id) == 0
    assert (
        await async_session.scalar(
            select(func.count()).select_from(OAuthGrant).where(OAuthGrant.subject == LIA.subject)
        )
        == 0
    )


async def test_the_persons_own_google_account_is_refused(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    await _own_gmail(async_session, test_user)
    the_persons_own = ProviderIdentity(
        subject="google-subject-of-the-person", email="someone@gmail.com"
    )

    with pytest.raises(ConnectionRefused) as refused:
        await activate_lia_mailbox(
            async_session,
            user_id,
            the_persons_own,
            _tokens(),
            CLIENT_ID,
            observation=MailboxObservation(
                address="someone@gmail.com",
                messages_total=24_000,
                history_id="9",
                other_instance_marker=False,
                has_own_marker=False,
            ),
            owner_gmail=None,
            acknowledged=True,
        )
    await async_session.rollback()

    assert refused.value.refusal is ConnectionRefusal.ALREADY_CONNECTED_MAILBOX
    assert await _mailbox_rows(async_session, user_id) == 0


async def test_scopes_that_do_not_cover_the_mailbox_are_refused(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)

    with pytest.raises(ConnectionRefused) as refused:
        await activate_lia_mailbox(
            async_session,
            user_id,
            LIA,
            _tokens(scopes="openid email https://www.googleapis.com/auth/gmail.readonly"),
            CLIENT_ID,
            observation=_observation(),
            owner_gmail=None,
            acknowledged=False,
        )

    assert refused.value.refusal is ConnectionRefusal.SCOPES_DENIED
    assert await _mailbox_rows(async_session, user_id) == 0


async def test_a_reconnection_keeps_its_history_position_and_takes_the_new_tokens(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    first = await _connected(async_session, user_id, history_id="1000")
    first.status = ConnectorStatus.ERROR
    await async_session.flush()

    # The mailbox now holds thousands of messages and moved on: neither asks again.
    again = await activate_lia_mailbox(
        async_session,
        user_id,
        LIA,
        _tokens("access-2"),
        CLIENT_ID,
        observation=_observation(history_id="7777", messages_total=4_000),
        owner_gmail=THEIR_GMAIL,
        acknowledged=False,
    )

    assert again.id == first.id and again.status is ConnectorStatus.ACTIVE
    metadata = again.connector_metadata or {}
    assert metadata[FIELD_LIA_MAILBOX_HISTORY_ID] == "1000"
    assert metadata[FIELD_LIA_MAILBOX_IDENTITY_CHECK] == "clear"
    grant = await async_session.get(OAuthGrant, again.oauth_grant_id)
    assert grant is not None
    stored = ConnectorCredentials.model_validate_json(decrypt_data(grant.credentials_encrypted))
    assert stored.access_token == "access-2"
    assert await _mailbox_rows(async_session, user_id) == 1


async def test_a_reconnection_whose_position_was_lost_starts_from_the_mailboxs_own(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    first = await _connected(async_session, user_id, history_id="1000")
    first.status = ConnectorStatus.ERROR
    # Nothing readable is left of where its sweep stood: half a position is none.
    first.connector_metadata = {
        key: value
        for key, value in (first.connector_metadata or {}).items()
        if key != FIELD_LIA_MAILBOX_HISTORY_ID
    }
    await async_session.flush()

    again = await activate_lia_mailbox(
        async_session,
        user_id,
        LIA,
        _tokens("access-2"),
        CLIENT_ID,
        observation=_observation(history_id="7777"),
        owner_gmail=THEIR_GMAIL,
        acknowledged=False,
    )

    # A mailbox with no position would never be swept: it gets the mailbox's own, whole.
    assert anchor_of(again.connector_metadata) is not None
    assert (again.connector_metadata or {})[FIELD_LIA_MAILBOX_HISTORY_ID] == "7777"


async def test_a_reconnection_on_another_google_account_is_refused_and_changes_nothing(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    first = await _connected(async_session, user_id)
    grant_id = first.oauth_grant_id

    with pytest.raises(ConnectionRefused) as refused:
        await activate_lia_mailbox(
            async_session,
            user_id,
            ProviderIdentity(subject="another-google-subject", email="other@gmail.com"),
            _tokens("access-2"),
            CLIENT_ID,
            observation=MailboxObservation(
                address="other@gmail.com",
                messages_total=0,
                history_id="5",
                other_instance_marker=False,
                has_own_marker=False,
            ),
            owner_gmail=None,
            acknowledged=False,
        )
    await async_session.rollback()

    assert refused.value.refusal is ConnectionRefusal.ACCOUNT_MISMATCH
    await async_session.refresh(first)
    assert first.oauth_grant_id == grant_id
    assert (first.connector_metadata or {})[FIELD_OAUTH_ACCOUNT_EMAIL] == (
        "lia.of.someone@gmail.com"
    )


async def test_a_row_left_without_its_account_starts_from_the_new_mailboxs_position(
    async_session: AsyncSession, test_user: User
) -> None:
    # A history position belongs to ONE mailbox: kept for another, it would name
    # nothing there and the sweep would read from nowhere.
    user_id = await _verified(async_session, test_user)
    first = await _connected(async_session, user_id, history_id="1000")
    grant = await async_session.get(OAuthGrant, first.oauth_grant_id)
    assert grant is not None
    await async_session.delete(grant)
    await async_session.flush()
    await async_session.refresh(first)
    assert first.oauth_grant_id is None

    again = await activate_lia_mailbox(
        async_session,
        user_id,
        ProviderIdentity(subject="another-google-subject", email="lia.two@gmail.com"),
        _tokens("access-2"),
        CLIENT_ID,
        observation=MailboxObservation(
            address="lia.two@gmail.com",
            messages_total=1,
            history_id="55",
            other_instance_marker=False,
            has_own_marker=False,
        ),
        owner_gmail=None,
        acknowledged=False,
    )

    assert again.id == first.id
    assert (again.connector_metadata or {})[FIELD_LIA_MAILBOX_HISTORY_ID] == "55"


async def test_a_mailbox_an_administrator_revoked_may_be_connected_as_another_account(
    async_session: AsyncSession, test_user: User
) -> None:
    # Revoked with its type, the mailbox is shown to nobody as connected: holding the
    # person to its former account would refuse them with nothing to disconnect.
    user_id = await _verified(async_session, test_user)
    first = await _connected(async_session, user_id, history_id="1000")
    former_grant_id = first.oauth_grant_id
    first.status = ConnectorStatus.REVOKED
    # Committed: the refusal below rolls its own transaction back, not this fact.
    await async_session.commit()
    another = ProviderIdentity(subject="another-google-subject", email="lia.two@gmail.com")
    its_mailbox = MailboxObservation(
        address="lia.two@gmail.com",
        messages_total=40,
        history_id="55",
        other_instance_marker=False,
        has_own_marker=False,
    )

    # A first connection again: the mailbox that already holds mail is asked about.
    with pytest.raises(ConnectionRefused) as refused:
        await activate_lia_mailbox(
            async_session,
            user_id,
            another,
            _tokens("access-2"),
            CLIENT_ID,
            observation=its_mailbox,
            owner_gmail=None,
            acknowledged=False,
        )
    assert refused.value.refusal is ConnectionRefusal.EXISTING_MAIL_UNACKNOWLEDGED
    await async_session.rollback()

    again = await activate_lia_mailbox(
        async_session,
        user_id,
        another,
        _tokens("access-2"),
        CLIENT_ID,
        observation=its_mailbox,
        owner_gmail=None,
        acknowledged=True,
    )

    assert again.status is ConnectorStatus.ACTIVE
    assert (again.connector_metadata or {})[FIELD_LIA_MAILBOX_HISTORY_ID] == "55"
    assert (again.connector_metadata or {})[FIELD_OAUTH_ACCOUNT_EMAIL] == "lia.two@gmail.com"
    assert await _mailbox_rows(async_session, user_id) == 1
    # The former account's credentials are not kept behind a mailbox that left them.
    assert await async_session.get(OAuthGrant, former_grant_id) is None


async def test_credentials_another_service_still_uses_are_never_deleted(
    async_session: AsyncSession, test_user: User
) -> None:
    # No journey puts a service of the person's on the mailbox's account; were a row to
    # say so all the same, losing its credentials would disconnect that service.
    user_id = await _verified(async_session, test_user)
    first = await _connected(async_session, user_id)
    former_grant_id = first.oauth_grant_id
    async_session.add(
        Connector(
            user_id=user_id,
            connector_type=ConnectorType.GOOGLE_CALENDAR,
            status=ConnectorStatus.ACTIVE,
            scopes=[],
            credentials_encrypted=first.credentials_encrypted,
            oauth_grant_id=former_grant_id,
        )
    )
    first.status = ConnectorStatus.REVOKED
    await async_session.commit()

    await activate_lia_mailbox(
        async_session,
        user_id,
        ProviderIdentity(subject="another-google-subject", email="lia.two@gmail.com"),
        _tokens("access-2"),
        CLIENT_ID,
        observation=MailboxObservation(
            address="lia.two@gmail.com",
            messages_total=0,
            history_id="55",
            other_instance_marker=False,
            has_own_marker=False,
        ),
        owner_gmail=None,
        acknowledged=False,
    )

    assert await async_session.get(OAuthGrant, former_grant_id) is not None


# --- the authorization journey ---------------------------------------------------


class _StateStore:
    def __init__(self) -> None:
        self.values: dict[str, dict[str, object]] = {}

    async def store_oauth_state(
        self, state: str, data: dict[str, object], *, expire_minutes: int
    ) -> None:
        self.values[state] = data

    async def get_oauth_state(self, state: str) -> dict[str, object] | None:
        return self.values.pop(state, None)


@pytest.fixture
def journey(monkeypatch: pytest.MonkeyPatch) -> _StateStore:
    """The OAuth state kept in memory, Google's answers and the mailbox's facts given."""
    store = _StateStore()
    monkeypatch.setattr(bulk_module, "get_redis_session", AsyncMock(return_value=object()))
    monkeypatch.setattr(bulk_module, "SessionService", lambda redis: store)
    monkeypatch.setattr(bulk_module, "get_redis_cache", AsyncMock(side_effect=RuntimeError))
    monkeypatch.setattr(bulk_module, "fetch_provider_keys", AsyncMock(return_value={"keys": []}))
    monkeypatch.setattr(bulk_module, "verify_provider_identity", lambda *args, **kwargs: LIA)
    monkeypatch.setattr(bulk_module, "observe_mailbox", AsyncMock(return_value=_observation()))
    monkeypatch.setattr(bulk_module, "read_owner_gmail", AsyncMock(return_value=THEIR_GMAIL))
    monkeypatch.setattr(bulk_module, "mark_instance", AsyncMock(return_value=True))

    async def exchange(self: OAuthFlowHandler, code: str, verifier: str) -> dict[str, object]:
        return {
            "access_token": "access-1",
            "refresh_token": "refresh-1",
            "expires_in": 3599,
            "scope": " ".join(("openid", "email", *GOOGLE_GMAIL_SCOPES)),
            "id_token": "provider-id-token",
        }

    monkeypatch.setattr(OAuthFlowHandler, "_exchange_code_for_tokens", exchange)
    return store


async def test_the_authorization_asks_for_the_account_then_for_its_mailbox(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    response = await BulkOAuthService(async_session).initiate_lia_mailbox(
        test_user.id, acknowledge_existing_mail=False
    )

    query = parse_qs(urlparse(response.authorization_url).query)
    assert query["scope"][0].split() == ["openid", "email", *GOOGLE_GMAIL_SCOPES]
    # Google must ask WHICH account: by default it would propose the person's own.
    assert query["prompt"] == ["select_account consent"]
    assert query["access_type"] == ["offline"]
    assert "login_hint" not in query
    assert query["redirect_uri"][0].endswith("/connectors/oauth-bulk/google/callback")
    stored = journey.values[response.state]
    assert stored["bulk_mode"] == "lia_mailbox"
    assert stored["connector_types"] == "google_lia_mailbox"
    assert stored["user_id"] == str(test_user.id)
    assert stored["acknowledged"] == "0"


async def test_a_reconnection_names_the_account_it_must_be(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    user_id = await _verified(async_session, test_user)
    connector = await _connected(async_session, user_id)
    connector.status = ConnectorStatus.ERROR
    await async_session.commit()

    response = await BulkOAuthService(async_session).initiate_lia_mailbox(
        user_id, acknowledge_existing_mail=True
    )

    query = parse_qs(urlparse(response.authorization_url).query)
    assert query["prompt"] == ["consent"]
    assert query["login_hint"] == ["lia.of.someone@gmail.com"]
    assert journey.values[response.state]["acknowledged"] == "1"


async def test_a_revoked_mailbox_asks_which_account_again(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    # Shown to nobody as connected, it is held to no account: naming its former one to
    # Google would hide the chooser from whoever wants another.
    user_id = await _verified(async_session, test_user)
    connector = await _connected(async_session, user_id)
    connector.status = ConnectorStatus.REVOKED
    await async_session.commit()

    response = await BulkOAuthService(async_session).initiate_lia_mailbox(
        user_id, acknowledge_existing_mail=False
    )

    query = parse_qs(urlparse(response.authorization_url).query)
    assert query["prompt"] == ["select_account consent"]
    assert "login_hint" not in query


async def test_a_type_the_administrator_closed_is_not_authorised(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    async_session.add(ConnectorGlobalConfig(connector_type=MAILBOX, is_enabled=False))
    await async_session.commit()

    with pytest.raises(AuthorizationError):
        await BulkOAuthService(async_session).initiate_lia_mailbox(
            test_user.id, acknowledge_existing_mail=False
        )
    assert journey.values == {}


async def test_the_return_connects_the_mailbox_once_and_marks_the_instance(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    user_id = await _verified(async_session, test_user)
    await async_session.commit()
    service = BulkOAuthService(async_session)
    initiated = await service.initiate_lia_mailbox(user_id, acknowledge_existing_mail=False)

    result = await service.complete_callback("google", "one-code", initiated.state)

    assert result.mode == "lia_mailbox"
    assert result.activated == (MAILBOX,)
    connector = await async_session.get(Connector, result.connector_id)
    assert connector is not None and connector.status is ConnectorStatus.ACTIVE
    assert (connector.connector_metadata or {})[FIELD_LIA_MAILBOX_IDENTITY_CHECK] == "clear"
    bulk_module.observe_mailbox.assert_awaited_once()
    bulk_module.mark_instance.assert_awaited_once_with(user_id)
    with pytest.raises(OAuthStateValidationError):
        await service.complete_callback("google", "one-code", initiated.state)


async def test_a_mailbox_that_already_carries_this_instances_marker_is_not_marked_again(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    user_id = await _verified(async_session, test_user)
    await async_session.commit()
    bulk_module.observe_mailbox.return_value = MailboxObservation(
        address="lia.of.someone@gmail.com",
        messages_total=2,
        history_id="1000",
        other_instance_marker=False,
        has_own_marker=True,
    )
    service = BulkOAuthService(async_session)
    initiated = await service.initiate_lia_mailbox(user_id, acknowledge_existing_mail=False)

    await service.complete_callback("google", "one-code", initiated.state)

    bulk_module.mark_instance.assert_not_awaited()


async def test_the_confirmation_given_before_leaving_is_the_one_the_return_reads(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    user_id = await _verified(async_session, test_user)
    await async_session.commit()
    bulk_module.observe_mailbox.return_value = _observation(messages_total=500)
    service = BulkOAuthService(async_session)

    unasked = await service.initiate_lia_mailbox(user_id, acknowledge_existing_mail=False)
    with pytest.raises(ConnectionRefused) as refused:
        await service.complete_callback("google", "one-code", unasked.state)
    await async_session.rollback()
    assert refused.value.refusal is ConnectionRefusal.EXISTING_MAIL_UNACKNOWLEDGED
    assert await _mailbox_rows(async_session, user_id) == 0
    bulk_module.mark_instance.assert_not_awaited()

    confirmed = await service.initiate_lia_mailbox(user_id, acknowledge_existing_mail=True)
    result = await service.complete_callback("google", "one-code", confirmed.state)
    assert result.activated == (MAILBOX,)


async def test_a_refusal_is_told_to_the_settings_page_by_its_code(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(*args: object, **kwargs: object) -> None:
        raise ConnectionRefused(ConnectionRefusal.OWNER_SENDING_IDENTITY)

    monkeypatch.setattr(BulkOAuthService, "complete_callback", refused)

    response = await bulk_oauth_callback("google", "state", "code", None, False, async_session)

    assert parse_qs(urlparse(response.headers["location"]).query)["connector_error"] == [
        "owner_sending_identity"
    ]


async def test_a_connected_mailbox_is_told_to_the_settings_page_as_a_connector(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    user_id = await _verified(async_session, test_user)
    await async_session.commit()
    initiated = await BulkOAuthService(async_session).initiate_lia_mailbox(
        user_id, acknowledge_existing_mail=False
    )

    response = await bulk_oauth_callback(
        "google", initiated.state, "one-code", None, False, async_session
    )

    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["connector_added"] == ["true"]
    assert query["connector_type"] == ["google_lia_mailbox"]
    assert await _mailbox_rows(async_session, user_id) == 1


# --- LIA's account is nobody else's -----------------------------------------------


async def test_the_persons_services_are_never_put_on_lias_google_account(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    mailbox = await _connected(async_session, user_id)
    rows = list((await async_session.scalars(select(Connector))).all())
    plan = plan_connection("google", rows, [ConnectorType.GOOGLE_CALENDAR])

    with pytest.raises(AssistantAccountError):
        await BulkOAuthService(async_session).activate_from_tokens(
            user_id,
            "google",
            plan,
            LIA,
            _tokens(scopes=" ".join(("openid", "email", *GOOGLE_CALENDAR_SCOPES))),
            CLIENT_ID,
            mode="connect",
        )
    await async_session.rollback()

    calendars = await async_session.scalar(
        select(func.count())
        .select_from(Connector)
        .where(Connector.connector_type == ConnectorType.GOOGLE_CALENDAR)
    )
    assert calendars == 0
    await async_session.refresh(mailbox)
    assert mailbox.status is ConnectorStatus.ACTIVE


async def test_lias_account_is_not_one_the_person_may_pick_for_their_services(
    async_session: AsyncSession, test_user: User, journey: _StateStore
) -> None:
    user_id = await _verified(async_session, test_user)
    # Stored under the instance's own OAuth client, as a real connection is.
    mailbox = await activate_lia_mailbox(
        async_session,
        user_id,
        LIA,
        _tokens(),
        settings.google_client_id,
        observation=_observation(),
        owner_gmail=None,
        acknowledged=False,
    )

    with pytest.raises(AssistantAccountError):
        await BulkOAuthService(async_session).initiate_connect_all(
            user_id, "google", mailbox.oauth_grant_id
        )
    assert journey.values == {}


async def test_the_persons_own_account_told_as_lias_reaches_the_page_by_its_code(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(*args: object, **kwargs: object) -> None:
        raise AssistantAccountError("This provider account is the assistant's own")

    monkeypatch.setattr(BulkOAuthService, "complete_callback", refused)

    response = await bulk_oauth_callback("google", "state", "code", None, False, async_session)

    assert parse_qs(urlparse(response.headers["location"]).query)["connector_error"] == [
        "assistant_account"
    ]


# --- what the settings read of it -------------------------------------------------


async def test_the_mailbox_is_told_absent_then_active_then_in_error(
    async_session: AsyncSession, test_user: User
) -> None:
    user_id = await _verified(async_session, test_user)
    assert await read_mailbox_view(async_session, user_id) == LiaMailboxView(
        state="absent", address=None, identity_check=None
    )

    connector = await _connected(async_session, user_id)
    assert await read_mailbox_view(async_session, user_id) == LiaMailboxView(
        state="active",
        address="lia.of.someone@gmail.com",
        identity_check="unknown",
        counts=LiaMailboxCounts(received=0, answered=0, set_aside=0, unproven=0),
    )

    connector.status = ConnectorStatus.ERROR
    await async_session.flush()
    in_error = await read_mailbox_view(async_session, user_id)
    assert in_error.state == "error" and in_error.address == "lia.of.someone@gmail.com"

    # Disconnected on purpose: nothing left to reconnect, the card offers to connect.
    connector.status = ConnectorStatus.REVOKED
    await async_session.flush()
    assert (await read_mailbox_view(async_session, user_id)).state == "absent"


# --- the routes -------------------------------------------------------------------


async def test_the_authorize_route_is_closed_with_the_capability(
    authenticated_client: tuple[AsyncClient, User], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = authenticated_client
    monkeypatch.setattr(settings, "lia_mailbox_enabled", False)

    response = await client.get("/api/v1/connectors/lia-mailbox/authorize")

    assert response.status_code == 403


async def test_the_authorize_route_starts_the_journey(
    authenticated_client: tuple[AsyncClient, User],
    journey: _StateStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = authenticated_client
    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)

    response = await client.get(
        "/api/v1/connectors/lia-mailbox/authorize", params={"acknowledge_existing_mail": "true"}
    )

    assert response.status_code == 200
    assert urlparse(response.json()["authorization_url"]).hostname == "accounts.google.com"
    (stored,) = journey.values.values()
    assert stored["acknowledged"] == "1"

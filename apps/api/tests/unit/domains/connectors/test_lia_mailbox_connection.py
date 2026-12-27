"""Which Google account may become LIA's mailbox, and what is read to decide it.

LIA moves to the trash whatever, in that mailbox, the person did not write. Connecting
the wrong account would therefore empty somebody's real inbox, so the connection is
judged before anything is stored — one case per refusal, and the cases that must pass.
The facts a judgement needs from Google are read with no cache: a stale label list
would hide another instance's marker.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

import src.domains.connectors.lia_mailbox_connection as connection
from src.core.config import settings
from src.core.oauth.flow_handler import OAuthTokenResponse
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.clients.google_gmail_settings_client import (
    GoogleGmailSettingsClient,
)
from src.domains.connectors.clients.google_lia_mailbox_client import GoogleLiaMailboxClient
from src.domains.connectors.lia_mailbox_connection import (
    ConnectionFacts,
    ConnectionRefusal,
    LinkedAccount,
    OwnerGmail,
    instance_label,
    judge_connection,
    mark_instance,
    observe_mailbox,
    owner_gmail_of,
    read_owner_gmail,
)
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit

NEW_MAILBOX = ConnectionFacts(
    owner_email="paul@example.com",
    owner_verified=True,
    mailbox_address="lia.of.paul@gmail.com",
    account_subject="google-subject-of-lia",
    own_accounts=(LinkedAccount(subject="google-subject-of-paul", email="paul.work@gmail.com"),),
    owner_gmail=OwnerGmail(primary="paul.home@gmail.com", aliases=frozenset()),
    messages_total=2,
    acknowledged=False,
    new_mailbox_max=10,
    known_subject=None,
    other_instance_marker=False,
)


# --- the judgement ---------------------------------------------------------------


def test_a_mailbox_made_for_lia_is_connected() -> None:
    assert judge_connection(NEW_MAILBOX) is None


def test_an_unverified_account_address_refuses() -> None:
    facts = replace(NEW_MAILBOX, owner_verified=False)
    assert judge_connection(facts) is ConnectionRefusal.OWNER_ADDRESS_UNVERIFIED


@pytest.mark.parametrize("spelling", ["paul@example.com", "Paul@Example.com"])
def test_the_persons_own_address_refuses(spelling: str) -> None:
    facts = replace(NEW_MAILBOX, mailbox_address=spelling)
    assert judge_connection(facts) is ConnectionRefusal.SAME_ACCOUNT


def test_the_persons_gmail_under_another_spelling_refuses() -> None:
    facts = replace(
        NEW_MAILBOX, owner_email="pa.ul@gmail.com", mailbox_address="paul+lia@googlemail.com"
    )
    assert judge_connection(facts) is ConnectionRefusal.SAME_ACCOUNT


def test_an_account_already_linked_by_its_subject_refuses() -> None:
    facts = replace(NEW_MAILBOX, account_subject="google-subject-of-paul")
    assert judge_connection(facts) is ConnectionRefusal.ALREADY_CONNECTED_MAILBOX


def test_an_account_already_linked_by_its_address_refuses() -> None:
    facts = replace(NEW_MAILBOX, mailbox_address="paulwork@gmail.com")
    assert judge_connection(facts) is ConnectionRefusal.ALREADY_CONNECTED_MAILBOX


def test_the_persons_own_gmail_refuses_even_when_no_grant_names_it() -> None:
    # A mailbox connected before grants existed has no linked account to compare.
    facts = replace(NEW_MAILBOX, own_accounts=(), mailbox_address="Paul.Home@gmail.com")
    assert judge_connection(facts) is ConnectionRefusal.ALREADY_CONNECTED_MAILBOX


def test_lias_address_treated_as_the_persons_alias_refuses() -> None:
    gmail = OwnerGmail(primary="paul.home@gmail.com", aliases=frozenset({"Lia.Of.Paul@gmail.com"}))
    facts = replace(NEW_MAILBOX, owner_gmail=gmail)
    assert judge_connection(facts) is ConnectionRefusal.OWNER_SENDING_IDENTITY


def test_an_unread_gmail_does_not_refuse() -> None:
    assert judge_connection(replace(NEW_MAILBOX, owner_gmail=None)) is None


def test_another_instances_marker_refuses() -> None:
    facts = replace(NEW_MAILBOX, other_instance_marker=True)
    assert judge_connection(facts) is ConnectionRefusal.IN_USE_BY_ANOTHER_INSTANCE


def test_a_mailbox_already_in_use_asks_first() -> None:
    facts = replace(NEW_MAILBOX, messages_total=11)
    assert judge_connection(facts) is ConnectionRefusal.EXISTING_MAIL_UNACKNOWLEDGED
    assert judge_connection(replace(facts, acknowledged=True)) is None


def test_the_bound_itself_does_not_ask() -> None:
    assert judge_connection(replace(NEW_MAILBOX, messages_total=10)) is None


def test_a_reconnection_keeps_its_account_and_is_not_asked_again() -> None:
    known = replace(NEW_MAILBOX, known_subject="google-subject-of-lia", messages_total=4_000)
    assert judge_connection(known) is None


def test_a_reconnection_on_another_account_refuses() -> None:
    other = replace(NEW_MAILBOX, known_subject="another-google-subject")
    assert judge_connection(other) is ConnectionRefusal.ACCOUNT_MISMATCH


def test_an_unverified_address_is_said_before_anything_else() -> None:
    facts = replace(
        NEW_MAILBOX,
        owner_verified=False,
        mailbox_address="paul@example.com",
        other_instance_marker=True,
    )
    assert judge_connection(facts) is ConnectionRefusal.OWNER_ADDRESS_UNVERIFIED


# --- the person's own Gmail ------------------------------------------------------


def test_the_persons_gmail_is_its_primary_and_the_addresses_it_treats_as_its_own() -> None:
    answer = {
        "sendAs": [
            {"sendAsEmail": "paul.home@gmail.com", "isPrimary": True},
            {"sendAsEmail": "lia.of.paul@gmail.com", "treatAsAlias": True},
            # Sent « on behalf of »: Gmail answers such a sender at its own address.
            {"sendAsEmail": "club@example.org", "treatAsAlias": False},
            {"displayName": "an entry naming no address", "treatAsAlias": True},
        ]
    }
    assert owner_gmail_of(answer) == OwnerGmail(
        primary="paul.home@gmail.com", aliases=frozenset({"lia.of.paul@gmail.com"})
    )


def test_a_gmail_stating_nothing_has_no_primary_and_no_alias() -> None:
    assert owner_gmail_of({}) == OwnerGmail(primary=None, aliases=frozenset())


@asynccontextmanager
async def _door(opened: object) -> AsyncIterator[object]:
    yield opened


def _open(opened: object, seen: list[ConnectorType]) -> Any:
    def open_client_by_type(connector_type: ConnectorType, user_id: object) -> Any:
        seen.append(connector_type)
        return _door(opened)

    return open_client_by_type


def _gmail_client() -> SimpleNamespace:
    return SimpleNamespace(credentials=ConnectorCredentials(access_token="a", refresh_token="r"))


async def test_the_persons_gmail_is_read_through_their_own_connector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[ConnectorType] = []
    opened = ActiveClient(_gmail_client(), ConnectorType.GOOGLE_GMAIL, None)
    monkeypatch.setattr(connection, "open_client_by_type", _open(opened, seen))
    closed: list[bool] = []

    async def list_send_as(self: GoogleGmailSettingsClient) -> dict[str, Any]:
        return {"sendAs": [{"sendAsEmail": "paul.home@gmail.com", "isPrimary": True}]}

    async def close(self: GoogleGmailSettingsClient) -> None:
        closed.append(True)

    monkeypatch.setattr(GoogleGmailSettingsClient, "list_send_as", list_send_as)
    monkeypatch.setattr(GoogleGmailSettingsClient, "close", close)

    gmail = await read_owner_gmail(uuid4())

    assert gmail == OwnerGmail(primary="paul.home@gmail.com", aliases=frozenset())
    assert seen == [ConnectorType.GOOGLE_GMAIL]
    assert closed == [True]


async def test_no_gmail_of_their_own_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        connection, "open_client_by_type", _open(ClientUnavailable.NO_CONNECTOR, [])
    )
    assert await read_owner_gmail(uuid4()) is None


async def test_a_gmail_that_cannot_be_read_is_unknown_and_never_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = ActiveClient(_gmail_client(), ConnectorType.GOOGLE_GMAIL, None)
    monkeypatch.setattr(connection, "open_client_by_type", _open(opened, []))
    closed: list[bool] = []

    async def list_send_as(self: GoogleGmailSettingsClient) -> dict[str, Any]:
        raise RuntimeError("the settings scope was never granted")

    async def close(self: GoogleGmailSettingsClient) -> None:
        closed.append(True)

    monkeypatch.setattr(GoogleGmailSettingsClient, "list_send_as", list_send_as)
    monkeypatch.setattr(GoogleGmailSettingsClient, "close", close)

    assert await read_owner_gmail(uuid4()) is None
    assert closed == [True]


# --- what the mailbox states of itself -------------------------------------------

TOKENS = OAuthTokenResponse(
    access_token="access", refresh_token="refresh", expires_in=3599, scope="openid email"
)


def _mailbox(
    monkeypatch: pytest.MonkeyPatch, profile: dict[str, Any], labels: dict[str, str]
) -> dict[str, Any]:
    """Answer the mailbox client's two reads; what was asked and closed is recorded."""
    seen: dict[str, Any] = {"closed": 0}

    async def get_profile(self: GoogleLiaMailboxClient) -> dict[str, Any]:
        return profile

    async def list_labels(self: GoogleLiaMailboxClient, use_cache: bool = True) -> dict[str, str]:
        seen["use_cache"] = use_cache
        return labels

    async def close(self: GoogleLiaMailboxClient) -> None:
        seen["closed"] += 1

    monkeypatch.setattr(GoogleLiaMailboxClient, "get_profile", get_profile)
    monkeypatch.setattr(GoogleLiaMailboxClient, "list_labels", list_labels)
    monkeypatch.setattr(GoogleLiaMailboxClient, "close", close)
    return seen


PROFILE = {"emailAddress": "lia.of.paul@gmail.com", "messagesTotal": 3, "historyId": "4242"}


@pytest.mark.parametrize(
    ("api_url", "label"),
    [
        ("https://lia.example.com", "lia-instance/lia.example.com"),
        ("http://localhost:8000/", "lia-instance/localhost:8000"),
    ],
)
def test_an_instance_is_named_by_the_host_it_is_served_from(
    monkeypatch: pytest.MonkeyPatch, api_url: str, label: str
) -> None:
    monkeypatch.setattr(settings, "api_url", api_url)
    assert instance_label() == label


async def test_a_mailbox_states_its_address_size_and_history_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "api_url", "https://lia.example.com")
    seen = _mailbox(monkeypatch, PROFILE, {"INBOX": "INBOX", "Label_1": "Receipts"})

    observation = await observe_mailbox(uuid4(), TOKENS)

    assert observation.address == "lia.of.paul@gmail.com"
    assert observation.messages_total == 3
    assert observation.history_id == "4242"
    assert not observation.other_instance_marker
    assert not observation.has_own_marker
    # Read at the provider, never from a cache: a kept list would hide a marker.
    assert seen["use_cache"] is False
    assert seen["closed"] == 1


async def test_another_instances_label_is_seen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "api_url", "https://lia.example.com")
    _mailbox(monkeypatch, PROFILE, {"Label_7": "LIA-Instance/other.example.net"})

    observation = await observe_mailbox(uuid4(), TOKENS)

    assert observation.other_instance_marker
    assert not observation.has_own_marker


async def test_this_instances_own_label_is_not_another_instance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "api_url", "https://lia.example.com")
    _mailbox(monkeypatch, PROFILE, {"Label_7": "lia-instance/LIA.example.com"})

    observation = await observe_mailbox(uuid4(), TOKENS)

    assert observation.has_own_marker
    assert not observation.other_instance_marker


@pytest.mark.parametrize("missing", ["emailAddress", "historyId"])
async def test_a_mailbox_that_does_not_state_itself_is_refused_and_its_client_closed(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    profile = {key: value for key, value in PROFILE.items() if key != missing}
    seen = _mailbox(monkeypatch, profile, {})

    with pytest.raises(ValueError, match="did not state"):
        await observe_mailbox(uuid4(), TOKENS)

    assert seen["closed"] == 1


# --- this instance's marker -------------------------------------------------------


async def test_the_marker_is_written_through_the_stored_connector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "api_url", "https://lia.example.com")
    written: list[str] = []

    async def get_or_create_label(name: str) -> dict[str, Any]:
        written.append(name)
        return {"id": "Label_9", "name": name}

    client = SimpleNamespace(get_or_create_label=get_or_create_label)
    seen: list[ConnectorType] = []
    opened = ActiveClient(client, ConnectorType.GOOGLE_LIA_MAILBOX, None)
    monkeypatch.setattr(connection, "open_client_by_type", _open(opened, seen))

    assert await mark_instance(uuid4()) is True
    assert written == ["lia-instance/lia.example.com"]
    assert seen == [ConnectorType.GOOGLE_LIA_MAILBOX]


async def test_a_marker_that_cannot_be_written_never_undoes_a_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def get_or_create_label(name: str) -> dict[str, Any]:
        raise RuntimeError("Gmail refused the label")

    opened = ActiveClient(
        SimpleNamespace(get_or_create_label=get_or_create_label),
        ConnectorType.GOOGLE_LIA_MAILBOX,
        None,
    )
    monkeypatch.setattr(connection, "open_client_by_type", _open(opened, []))
    assert await mark_instance(uuid4()) is False

    monkeypatch.setattr(
        connection, "open_client_by_type", _open(ClientUnavailable.NO_CONNECTOR, [])
    )
    assert await mark_instance(uuid4()) is False

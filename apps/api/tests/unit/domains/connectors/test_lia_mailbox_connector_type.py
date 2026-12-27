"""LIA's own mailbox as a connector type: Google, the assistant's, in no category.

The type is a Gmail account that is NOT the person's. Three things follow, each a defect
if it drifts: activating it must switch off no mailbox of the person's (it conflicts with
nothing), the grouped Google consent must never carry it (it is another Google account),
and a refresh of its grant must keep it active (the refresh holds every connector of a
grant to its declared scopes).
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from src.core.constants import GOOGLE_GMAIL_SCOPES
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.google_lia_mailbox_client import GoogleLiaMailboxClient
from src.domains.connectors.clients.registry import ClientRegistry
from src.domains.connectors.models import (
    CONNECTOR_FUNCTIONAL_CATEGORIES,
    ConnectorStatus,
    ConnectorType,
    get_conflicting_connector_types,
    get_connector_display_name,
    get_functional_category,
)
from src.domains.connectors.oauth_bulk import (
    bulk_reconnect_provider,
    connectable_provider_types,
    dedicated_account_scopes,
    scopes_cover_connector,
    scopes_for_connector,
    serves_assistant,
)

pytestmark = pytest.mark.unit

MAILBOX = ConnectorType.GOOGLE_LIA_MAILBOX


def _row(kind: ConnectorType, grant_id: UUID | None) -> SimpleNamespace:
    """What the grant rule reads of a connector row."""
    return SimpleNamespace(connector_type=kind, oauth_grant_id=grant_id)


def test_it_is_a_google_oauth_connector_that_is_the_assistants() -> None:
    assert MAILBOX.value == "google_lia_mailbox"
    assert MAILBOX.is_google and MAILBOX.is_oauth
    assert MAILBOX.is_assistant_owned
    assert MAILBOX in ConnectorType.get_assistant_owned_types()
    assert get_connector_display_name(MAILBOX) == "Gmail for LIA"


def test_no_service_of_the_person_is_the_assistants() -> None:
    others = [kind for kind in ConnectorType if kind is not MAILBOX]
    assert not any(kind.is_assistant_owned for kind in others)


def test_it_belongs_to_no_category_and_conflicts_with_nothing() -> None:
    assert get_functional_category(MAILBOX) is None
    assert get_conflicting_connector_types(MAILBOX) == frozenset()
    assert all(MAILBOX not in members for members in CONNECTOR_FUNCTIONAL_CATEGORIES.values())
    # Activating a mailbox of the person's must never name it as a competitor either.
    assert MAILBOX not in get_conflicting_connector_types(ConnectorType.GOOGLE_GMAIL)


def test_the_grouped_consent_never_offers_it() -> None:
    assert MAILBOX not in connectable_provider_types("google", [])


@pytest.mark.parametrize("status", list(ConnectorStatus))
def test_the_grouped_reconnection_never_takes_it(status: ConnectorStatus) -> None:
    assert bulk_reconnect_provider(MAILBOX, status) is None


def test_a_refresh_of_its_grant_keeps_it_active() -> None:
    assert scopes_for_connector(MAILBOX) == tuple(GOOGLE_GMAIL_SCOPES)
    assert scopes_cover_connector(MAILBOX, set(GOOGLE_GMAIL_SCOPES))
    assert not scopes_cover_connector(MAILBOX, {"https://www.googleapis.com/auth/gmail.readonly"})


def test_its_own_consent_asks_who_the_account_is_then_for_its_mailbox() -> None:
    # The signed identity is what tells LIA's account from the person's.
    assert dedicated_account_scopes(MAILBOX) == ("openid", "email", *GOOGLE_GMAIL_SCOPES)


@pytest.mark.parametrize("kind", [ConnectorType.GOOGLE_GMAIL, ConnectorType.BRAVE_SEARCH])
def test_a_service_on_the_persons_account_has_no_consent_of_its_own(kind: ConnectorType) -> None:
    with pytest.raises(ValueError, match="account of its own"):
        dedicated_account_scopes(kind)


def test_a_grant_that_serves_the_assistant_is_known_as_such() -> None:
    lias, theirs = uuid4(), uuid4()
    rows = [_row(MAILBOX, lias), _row(ConnectorType.GOOGLE_CALENDAR, theirs)]

    assert serves_assistant(lias, rows)
    assert not serves_assistant(theirs, rows)
    assert not serves_assistant(uuid4(), rows)
    # A row with no grant at all (a connection made before grants) is nobody's account.
    assert not serves_assistant(lias, [_row(MAILBOX, None)])


def test_its_client_is_the_gmail_client_under_its_own_type() -> None:
    assert ClientRegistry.get_client_class(MAILBOX) is GoogleLiaMailboxClient
    assert issubclass(GoogleLiaMailboxClient, GoogleGmailClient)
    assert GoogleLiaMailboxClient.connector_type is MAILBOX
    # The person's Gmail keeps its own client and its own type.
    assert ClientRegistry.get_client_class(ConnectorType.GOOGLE_GMAIL) is GoogleGmailClient
    assert GoogleGmailClient.connector_type is ConnectorType.GOOGLE_GMAIL

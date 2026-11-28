"""A connector row's stored API-key credentials, read whatever the row's status (ADR-280).

A switched-off connector keeps the person's key: what remains OWED after the
switch — the end of a call already placed, the cleanup of what the connector
left at its vendor — still needs it. ``ConnectorService.get_api_key_credentials``
answers only for an ACTIVE row (using a key to ACT); this read is the other one.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest

from src.core.security import encrypt_data
from src.domains.connectors.api_key_credentials import stored_api_key_credentials
from src.domains.connectors.models import Connector, ConnectorStatus
from src.domains.connectors.schemas import APIKeyCredentials

pytestmark = pytest.mark.unit


def _row(status: ConnectorStatus, *, blob: str | None = None) -> Connector:
    stored = APIKeyCredentials(api_key="key-of-the-person", api_secret="signing-secret")
    return cast(
        "Connector",
        SimpleNamespace(
            id=uuid4(),
            status=status,
            credentials_encrypted=encrypt_data(stored.model_dump_json()) if blob is None else blob,
        ),
    )


@pytest.mark.parametrize("status", list(ConnectorStatus))
def test_the_stored_key_is_read_whatever_the_rows_status(status: ConnectorStatus) -> None:
    credentials = stored_api_key_credentials(_row(status))

    assert credentials is not None
    assert credentials.api_key == "key-of-the-person"
    assert credentials.api_secret == "signing-secret"


@pytest.mark.parametrize(
    "blob",
    ["not-an-encrypted-value", "", encrypt_data("{}"), encrypt_data("not json")],
    ids=["undecipherable", "empty", "no-key-inside", "not-json"],
)
def test_an_unreadable_value_is_no_credentials_never_an_error(blob: str) -> None:
    # What is owed after a switch is best effort: an unreadable key must not
    # hold the person's own disconnect, nor turn a vendor's event into a 500.
    assert stored_api_key_credentials(_row(ConnectorStatus.INACTIVE, blob=blob)) is None

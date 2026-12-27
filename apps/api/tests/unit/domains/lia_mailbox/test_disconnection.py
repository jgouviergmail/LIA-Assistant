"""What leaves with LIA's mailbox, where a real database adds nothing (spec 2026-12-23, §5).

The transitions are proven on PostgreSQL (``tests/integration/test_lia_mailbox_disconnection.py``).
Here: a token that cannot be read is a label left and never a disconnection refused, a
database failure stays the unlink's own, the provider is asked within a bound, and the
boot installs the part and refuses a seam nobody claimed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from src.core.exceptions import ValidationError
from src.domains.connectors.errors import ConnectorRevokedError
from src.domains.connectors.lia_mailbox_connection import instance_label
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.service import ConnectorService
from src.domains.lia_mailbox import disconnection
from src.domains.lia_mailbox.disconnection import leave_mailbox
from src.domains.shared import connector_unlink
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit

MAILBOX = ConnectorType.GOOGLE_LIA_MAILBOX
TOKEN = ConnectorCredentials(access_token="a", refresh_token="r")


@pytest.fixture
def forgotten(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The removal of the account's rows, recorded: a real one needs the database."""
    forget = AsyncMock()
    monkeypatch.setattr(disconnection, "forget_exchanges", forget)
    return forget


def _reading(monkeypatch: pytest.MonkeyPatch, outcome: Any) -> None:
    """Make the read of the stored token end one way."""
    read = (
        AsyncMock(side_effect=outcome)
        if isinstance(outcome, BaseException)
        else AsyncMock(return_value=outcome)
    )
    monkeypatch.setattr(ConnectorService, "read_connector_credentials", read)


@pytest.mark.parametrize(
    "unreadable",
    [
        ConnectorRevokedError(MAILBOX, uuid4()),
        ValidationError("Failed to decrypt connector credentials"),
        ValueError("Failed to decrypt data"),
    ],
)
async def test_a_token_that_cannot_be_read_is_a_label_left_never_a_disconnection_refused(
    monkeypatch: pytest.MonkeyPatch, forgotten: AsyncMock, unreadable: Exception
) -> None:
    _reading(monkeypatch, unreadable)
    db, user_id = AsyncMock(), uuid4()

    assert await leave_mailbox(db, user_id) is None

    # The rows leave all the same: they are the unlink's, not the label's.
    forgotten.assert_awaited_once_with(db, user_id)


async def test_a_connector_that_holds_no_token_is_asked_nothing(
    monkeypatch: pytest.MonkeyPatch, forgotten: AsyncMock
) -> None:
    """No active connector, or one whose grant is gone: nothing to ask the provider with."""
    db, user_id = AsyncMock(), uuid4()
    for stored in (None, SimpleNamespace(current=None)):
        _reading(monkeypatch, stored)

        assert await leave_mailbox(db, user_id) is None

    assert forgotten.await_count == 2


async def test_a_database_failure_is_the_unlink_s_own_and_is_raised(
    monkeypatch: pytest.MonkeyPatch, forgotten: AsyncMock
) -> None:
    _reading(monkeypatch, OperationalError("select", {}, Exception("connection lost")))

    with pytest.raises(OperationalError):
        await leave_mailbox(AsyncMock(), uuid4())


async def test_the_rows_are_removed_before_anything_is_read_of_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What cannot be removed stops the unlink before it reads a token it will not use."""
    order: list[str] = []

    async def forget(*_: Any) -> None:
        order.append("rows")

    async def read(*_: Any) -> None:
        order.append("token")

    monkeypatch.setattr(disconnection, "forget_exchanges", forget)
    monkeypatch.setattr(ConnectorService, "read_connector_credentials", read)

    await leave_mailbox(AsyncMock(), uuid4())

    assert order == ["rows", "token"]


class _Client:
    """The mailbox's client, as the removal uses it."""

    def __init__(
        self, labels: dict[str, str], *, waits: bool = False, breaks: bool = False
    ) -> None:
        self.labels, self.waits, self.breaks = labels, waits, breaks
        self.deleted: list[str] = []

    async def list_labels(self, use_cache: bool = True) -> dict[str, str]:
        assert use_cache is False
        if self.waits:
            await asyncio.Event().wait()
        if self.breaks:
            raise RuntimeError("the provider answered nothing readable")
        return self.labels

    async def delete_label(self, label_id: str) -> bool:
        self.deleted.append(label_id)
        return True


def _opening(monkeypatch: pytest.MonkeyPatch, client: _Client) -> list[ConnectorCredentials]:
    """Open that client in place of the real one; the tokens it was opened with."""
    handed: list[ConnectorCredentials] = []

    @asynccontextmanager
    async def opened(_: Any, credentials: ConnectorCredentials) -> AsyncIterator[_Client]:
        handed.append(credentials)
        yield client

    monkeypatch.setattr(disconnection, "_unlinked_client", opened)
    return handed


async def test_the_label_is_removed_on_the_token_read_before_the_connector_went(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _Client({"Label_1": "Factures", "Label_2": instance_label()})
    handed = _opening(monkeypatch, client)

    await disconnection._remove_instance_label(uuid4(), TOKEN)

    assert client.deleted == ["Label_2"]
    assert handed == [TOKEN]


async def test_a_provider_that_does_not_answer_is_waited_for_within_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The person waits on that click, and the unlink is already done."""
    client = _Client({}, waits=True)
    _opening(monkeypatch, client)
    monkeypatch.setattr(disconnection, "LIA_MAILBOX_LABEL_REMOVAL_TIMEOUT_SECONDS", 0.01)

    await asyncio.wait_for(disconnection._remove_instance_label(uuid4(), TOKEN), timeout=5)

    assert client.deleted == []


async def test_a_provider_that_breaks_never_raises_out_of_the_removal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _opening(monkeypatch, _Client({}, breaks=True))

    await disconnection._remove_instance_label(uuid4(), TOKEN)


async def test_a_stop_of_the_request_is_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a failure is a label left: a cancellation stays the caller's."""
    _opening(monkeypatch, _Client({}, waits=True))
    removing = asyncio.create_task(disconnection._remove_instance_label(uuid4(), TOKEN))
    await asyncio.sleep(0)

    removing.cancel()

    with pytest.raises(asyncio.CancelledError):
        await removing


class TestTheBoot:
    def test_the_boot_calls_the_step(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.domains.lia_mailbox import ports

        installed = Mock()
        monkeypatch.setattr(ports, "install_unlink_part", installed)
        monkeypatch.setattr(ports, "install_lia_address_port", Mock())

        ports.install_ports()

        installed.assert_called_once_with()

    def test_the_boot_s_step_offers_the_domain_s_own_part(self) -> None:
        from src.infrastructure.startup.registries import _install_lia_mailbox_ports

        _install_lia_mailbox_ports()

        assert connector_unlink.unlink_part_is_offered(MAILBOX.value)
        assert connector_unlink._parts[MAILBOX.value] is leave_mailbox

    def test_it_refuses_to_boot_on_a_seam_nobody_claimed(self) -> None:
        from src.infrastructure.startup.registries import _install_lia_mailbox_ports

        with (
            patch("src.domains.lia_mailbox.disconnection.offer_unlink_part"),
            pytest.raises(StartupCompletenessError, match="unlink"),
        ):
            _install_lia_mailbox_ports()

"""The transport behind the sending door: the person's own mailbox, to where the iPhone listens.

Spec 2026-11-18, § 5.1, § 5.2 and § 5.4: one command e-mail per recipient, sent once from the
active mail connector to the address the iPhone receives (the mailbox's own, or one the person
proved theirs), and the one e-mail proving such an address; each outcome classified by the
providers' act contract — a request that left and whose answer was lost is ``unknown``, never
« try again ».
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
import pytest

from src.core.exceptions import AuthenticationError, ConnectorAPIError, ResourceConflictError
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.models import ConnectorType
from src.domains.sms import sending_transport
from src.domains.sms.sending_transport import (
    HandOff,
    Mailbox,
    hand_off,
    open_mailbox,
    require_ready,
    send_destination_code,
)

pytestmark = pytest.mark.unit

_ADDRESS = "jeanne@example.org"
_PHONE_MAILBOX = "jeanne.phone@outlook.example"
_CODE = "A" * 32
_REQUEST = httpx.Request("POST", "https://provider.example/send")


class _Client:
    """A provider client double: states an address, sends or fails as scripted."""

    def __init__(self, *, address: str | None = _ADDRESS, failure: BaseException | None = None):
        self.address = address
        self.failure = failure
        self.sent: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def get_own_address(self) -> str | None:
        return self.address

    async def send_email(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        self.sent.append((args, kwargs))
        if self.failure is not None:
            raise self.failure
        return {"id": "m1"}


def _door(
    opened: ActiveClient | ClientUnavailable,
) -> Callable[..., AbstractAsyncContextManager[Any]]:
    @asynccontextmanager
    async def door(category: str, user_id: object, **kwargs: Any) -> AsyncIterator[Any]:
        assert category == "email" and kwargs == {"fresh": True}
        yield opened

    return door


async def _open(
    monkeypatch: pytest.MonkeyPatch, opened: ActiveClient | ClientUnavailable
) -> Mailbox:
    monkeypatch.setattr(sending_transport, "open_active_client", _door(opened))
    async with open_mailbox(uuid4()) as mailbox:
        return mailbox


class TestTheMailbox:
    async def test_a_connector_stating_its_address_is_ready(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = _Client()
        mailbox = await _open(monkeypatch, ActiveClient(client, ConnectorType.GOOGLE_GMAIL, None))
        assert (mailbox.readiness, mailbox.provider, mailbox.address) == (
            "ready",
            "google",
            _ADDRESS,
        )
        assert mailbox.client is client

    async def test_no_connector_and_no_address_say_why(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        none = await _open(monkeypatch, ClientUnavailable.NO_CONNECTOR)
        silent = await _open(
            monkeypatch,
            ActiveClient(_Client(address=None), ConnectorType.MICROSOFT_OUTLOOK, None),
        )
        assert (none.readiness, none.address) == ("none", None)
        assert (silent.readiness, silent.provider, silent.address) == (
            "no_address",
            "microsoft",
            None,
        )

    @pytest.mark.parametrize(
        ("mailbox", "code"),
        [
            (Mailbox("none"), "MAIL_CONNECTOR_NONE"),
            (Mailbox("no_address"), "MAIL_CONNECTOR_NO_ADDRESS"),
        ],
        ids=["none", "no-address"],
    )
    def test_sending_needs_a_ready_mailbox(self, mailbox: Mailbox, code: str) -> None:
        with pytest.raises(ResourceConflictError) as refused:
            require_ready(mailbox)
        detail: object = refused.value.detail
        assert detail == {"error_code": code}


class TestTheHandOff:
    async def test_one_plain_email_to_the_own_address_with_the_code_as_subject(self) -> None:
        client = _Client()
        result = await hand_off(
            Mailbox("ready", "google", _ADDRESS, client),
            _ADDRESS,
            "+33612345678",
            "Ligne 1\nLigne 2",
            _CODE,
        )
        assert result == HandOff("emailed")
        assert client.sent == [
            (
                (_ADDRESS, _CODE, "+33612345678\nLigne 1\nLigne 2"),
                {"is_html": False, "single_attempt": True},
            )
        ]

    async def test_the_command_goes_from_the_mailbox_to_the_address_the_iphone_receives(
        self,
    ) -> None:
        client = _Client()
        mailbox = Mailbox("ready", "google", _ADDRESS, client)
        assert await hand_off(mailbox, _PHONE_MAILBOX, "+33612345678", "t", _CODE) == HandOff(
            "emailed"
        )
        assert client.sent[0][0] == (_PHONE_MAILBOX, _CODE, "+33612345678\nt")

    @pytest.mark.parametrize(
        ("failure", "expected"),
        [
            (
                ConnectorAPIError(connector_type="google_gmail", status_code=400, detail="x"),
                HandOff("failed", "provider_refused"),
            ),
            (AuthenticationError(), HandOff("failed", "reconnect_required")),
            (httpx.ConnectError("c", request=_REQUEST), HandOff("failed", "provider_unavailable")),
            (httpx.ReadTimeout("t", request=_REQUEST), HandOff("unknown", "outcome_unknown")),
            (RuntimeError("anything else"), HandOff("unknown", "outcome_unknown")),
        ],
        ids=["refused", "reconnect", "never-left", "lost-answer", "unclassified"],
    )
    async def test_a_failure_is_settled_by_what_it_means(
        self, failure: BaseException, expected: HandOff
    ) -> None:
        client = _Client(failure=failure)
        mailbox = Mailbox("ready", "google", _ADDRESS, client)
        assert await hand_off(mailbox, _ADDRESS, "+33612345678", "t", _CODE) == expected
        assert await send_destination_code(mailbox, _PHONE_MAILBOX, "s", "b") == expected
        assert len(client.sent) == 2

    async def test_a_cancellation_is_not_an_outcome(self) -> None:
        client = _Client(failure=asyncio.CancelledError())
        mailbox = Mailbox("ready", "google", _ADDRESS, client)
        with pytest.raises(asyncio.CancelledError):
            await hand_off(mailbox, _ADDRESS, "+33612345678", "t", _CODE)
        with pytest.raises(asyncio.CancelledError):
            await send_destination_code(mailbox, _PHONE_MAILBOX, "s", "b")

    async def test_nothing_leaves_through_a_mailbox_that_is_not_ready(self) -> None:
        with pytest.raises(ResourceConflictError):
            await hand_off(Mailbox("none"), _ADDRESS, "+33612345678", "t", _CODE)
        with pytest.raises(ResourceConflictError):
            await send_destination_code(Mailbox("no_address", "google"), _PHONE_MAILBOX, "s", "b")

    async def test_the_proving_mail_goes_once_to_the_address_to_prove(self) -> None:
        client = _Client()
        mailbox = Mailbox("ready", "google", _ADDRESS, client)
        result = await send_destination_code(mailbox, _PHONE_MAILBOX, "Subject", "Code: 123456")
        assert result == HandOff("emailed")
        assert client.sent == [
            (
                (_PHONE_MAILBOX, "Subject", "Code: 123456"),
                {"is_html": False, "single_attempt": True},
            )
        ]

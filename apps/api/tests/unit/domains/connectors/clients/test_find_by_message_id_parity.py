"""A message found again by its Message-ID, on the three providers (the way back, 2026-11-25).

A Graph id changes when a message moves and an IMAP UID names it in ONE folder; its
``Message-ID`` stays. Each client answers the id a message carrying it has NOW — a copy
outside the trash before one in it, nothing marked read — or None when none does. Only a plain
``<…>`` is ever searched: the header is the sender's, and nothing else reaches a query. And each
says whether a message is in the trash, which no read of a message says the same way.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.clients.apple_imap import mailbox_account_scope
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.message_id_header import plain_message_id
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.clients.normalizers.imap_handles import message_handle, scope_digest
from src.domains.connectors.schemas import AppleCredentials, ConnectorCredentials
from tests.unit.domains.connectors.clients.imap_fakes import FakeImap

pytestmark = pytest.mark.unit

ME = "jane@icloud.com"
WANTED = "<m-1@example.com>"


def _credentials() -> ConnectorCredentials:
    return ConnectorCredentials(
        access_token="token",
        refresh_token="refresh",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


class _Requests:
    """The request seam of an OAuth client: what was asked, and the answer of each endpoint."""

    def __init__(self, answer: dict[str, Any], **by_endpoint: dict[str, Any]) -> None:
        self.answer = answer
        self.by_endpoint = by_endpoint
        self.asked: list[tuple[str, str, dict[str, Any]]] = []

    async def __call__(
        self, method: str, endpoint: str, params: dict[str, Any] | None = None, **_: Any
    ) -> dict[str, Any]:
        self.asked.append((method, endpoint, dict(params or {})))
        return self.by_endpoint.get(endpoint.rsplit("/", 1)[-1], self.answer)


@pytest.mark.parametrize(
    "value", ["", "m-1@example.com", "<m 1@example.com>", '<m"1@example.com>', "<a\\b@x>", None]
)
def test_only_a_plain_header_is_ever_searched(value: str | None) -> None:
    assert plain_message_id(value) is None
    assert plain_message_id(f"  {WANTED}\n") == WANTED


class TestGmail:
    def _client(self, requests: _Requests) -> GoogleGmailClient:
        client = GoogleGmailClient(uuid4(), _credentials(), MagicMock())
        client._make_request = requests  # the fake IS the request seam
        return client

    async def test_the_message_carrying_it_is_found_trash_and_spam_included(self) -> None:
        requests = _Requests({"messages": [{"id": "18f0"}, {"id": "18f1"}]})

        assert await self._client(requests).find_by_message_id(WANTED) == "18f0"

        ((method, endpoint, params),) = requests.asked
        assert (method, endpoint) == ("GET", "/users/me/messages")
        assert params["q"] == "rfc822msgid:m-1@example.com"
        assert params["includeSpamTrash"] is True

    async def test_none_carries_it(self) -> None:
        assert await self._client(_Requests({})).find_by_message_id(WANTED) is None

    async def test_a_header_that_is_not_plain_asks_nothing(self) -> None:
        requests = _Requests({"messages": [{"id": "18f0"}]})
        assert await self._client(requests).find_by_message_id("<m 1@x>") is None
        assert requests.asked == []

    @pytest.mark.parametrize(("labels", "trashed"), [(["TRASH"], True), (["INBOX"], False)])
    async def test_the_trash_is_a_label(self, labels: list[str], trashed: bool) -> None:
        client = self._client(_Requests({}))
        client.get_message = AsyncMock(return_value={"id": "18f0", "labelIds": labels})

        assert await client.in_trash("18f0") is trashed
        assert client.get_message.await_args.kwargs["use_cache"] is False


class TestOutlook:
    def _client(self, requests: _Requests) -> MicrosoftOutlookClient:
        client = MicrosoftOutlookClient(uuid4(), _credentials(), MagicMock())
        client._make_request = requests  # the fake IS the request seam
        return client

    async def test_the_message_carrying_it_is_found_whatever_its_folder(self) -> None:
        requests = _Requests({"value": [{"id": "AAMk-moved"}]})

        assert await self._client(requests).find_by_message_id(WANTED) == "AAMk-moved"

        ((method, endpoint, params),) = requests.asked
        assert (method, endpoint) == ("GET", "/me/messages")
        assert params["$filter"] == f"internetMessageId eq '{WANTED}'"
        assert params["$select"] == "id"

    async def test_a_quote_in_the_header_is_doubled_in_the_filter(self) -> None:
        requests = _Requests({"value": []})

        assert await self._client(requests).find_by_message_id("<o'hara@example.com>") is None

        assert requests.asked[0][2]["$filter"] == "internetMessageId eq '<o''hara@example.com>'"

    @pytest.mark.parametrize(("folder", "trashed"), [("F-deleted", True), ("F-inbox", False)])
    async def test_the_trash_is_the_deleted_items_folder(self, folder: str, trashed: bool) -> None:
        requests = _Requests(
            {"parentFolderId": folder}, deleteditems={"id": "F-deleted", "displayName": "x"}
        )

        assert await self._client(requests).in_trash("AAMk-1") is trashed

        endpoints = [endpoint for _, endpoint, _ in requests.asked]
        assert endpoints == ["/me/messages/AAMk-1", "/me/mailFolders/deleteditems"]


class TestApple:
    @pytest.fixture
    def imap(self) -> FakeImap:
        return FakeImap()

    @pytest.fixture
    def client(self, imap: FakeImap) -> Iterator[AppleEmailClient]:
        instance = AppleEmailClient(
            user_id=uuid4(),
            credentials=AppleCredentials(apple_id=ME, app_password="abcd-efgh-ijkl-mnop"),
            connector_service=MagicMock(),
        )
        breaker = MagicMock(
            check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock()
        )
        with (
            patch("src.domains.connectors.clients.apple_mailbox_acts_mixin.MailBox", imap),
            patch.object(instance, "_rate_limit", AsyncMock()),
            patch.object(instance, "_get_circuit_breaker", MagicMock(return_value=breaker)),
            patch("asyncio.sleep", AsyncMock()),
        ):
            yield instance

    @staticmethod
    def _mail(message_id: str = WANTED) -> EmailMessage:
        mail = EmailMessage()
        mail["From"] = "paul@example.com"
        mail["To"] = ME
        mail["Subject"] = "Dîner"
        mail["Message-ID"] = message_id
        mail.set_content("À samedi.")
        return mail

    def _handle(self, imap: FakeImap, folder: str, uid: str) -> str:
        scope = scope_digest(mailbox_account_scope(ME), folder, imap.uid_validity[folder])
        return message_handle(folder, uid, scope=scope)

    async def test_a_message_moved_to_another_folder_is_found_there(
        self, imap: FakeImap, client: AppleEmailClient
    ) -> None:
        imap.store["Archive"] = {}
        uid = imap.put("Archive", self._mail())
        imap.put("INBOX", self._mail("<other@example.com>"))

        assert await client.find_by_message_id(WANTED) == self._handle(imap, "Archive", uid)

    async def test_a_copy_outside_the_trash_comes_before_one_in_it(
        self, imap: FakeImap, client: AppleEmailClient
    ) -> None:
        imap.put("Deleted Messages", self._mail())
        uid = imap.put("INBOX", self._mail())

        assert await client.find_by_message_id(WANTED) == self._handle(imap, "INBOX", uid)

    async def test_a_message_only_in_the_trash_is_found_there(
        self, imap: FakeImap, client: AppleEmailClient
    ) -> None:
        uid = imap.put("Deleted Messages", self._mail())

        found = await client.find_by_message_id(WANTED)

        assert found == self._handle(imap, "Deleted Messages", uid)

    async def test_the_trash_is_the_folder_the_server_flags_so(
        self, imap: FakeImap, client: AppleEmailClient
    ) -> None:
        trashed = imap.put("Deleted Messages", self._mail())
        kept = imap.put("INBOX", self._mail())

        assert await client.in_trash(self._handle(imap, "Deleted Messages", trashed)) is True
        assert await client.in_trash(self._handle(imap, "INBOX", kept)) is False

    async def test_none_carries_it_and_a_header_that_is_not_plain_opens_no_session(
        self, imap: FakeImap, client: AppleEmailClient
    ) -> None:
        imap.put("INBOX", self._mail("<other@example.com>"))
        assert await client.find_by_message_id(WANTED) is None
        sessions = imap.sessions
        assert await client.find_by_message_id("not a header") is None
        assert imap.sessions == sessions

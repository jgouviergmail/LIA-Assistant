"""Which messages a query lists, newest first, read without reading one — on every provider.

A reader reconciling its own rows with a folder (the inbox analysis) needs the ids alone: a
Gmail search reads each hit (one request each), Graph's and IMAP's listings fetch envelopes.
What must hold on the three clients: ONE request per page and no message read, the query
translated as the client's search translates it, the ids the client's other doors take (an
IMAP id carries its folder and UIDVALIDITY), newest first, and a continuation followed as the
search follows it — a Graph token only on the Graph host, an IMAP offset into the same order.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import MAIL_REFS_PAGE_MAX, MICROSOFT_GRAPH_BASE_URL
from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.clients.apple_imap import mailbox_scope
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.clients.normalizers.imap_handles import message_handle
from src.domains.connectors.schemas import AppleCredentials, ConnectorCredentials

pytestmark = [pytest.mark.unit]

APPLE_MODULE = "src.domains.connectors.clients.apple_mail_refs"


class TestGmail:
    @pytest.fixture
    def gmail(self) -> GoogleGmailClient:
        client = GoogleGmailClient.__new__(GoogleGmailClient)  # no network, no token refresh
        client.credentials = ConnectorCredentials(access_token="test")
        client.user_id = uuid4()  # type: ignore[attr-defined]
        return client

    async def test_one_request_lists_the_ids_and_no_hit_is_read(
        self, gmail: GoogleGmailClient
    ) -> None:
        request = AsyncMock(
            return_value={
                "messages": [{"id": "m3", "threadId": "t3"}, {"id": "m2", "threadId": "t2"}],
                "nextPageToken": "tok-2",
            }
        )
        reader = AsyncMock()
        with (
            patch.object(gmail, "_make_request", request),
            patch.object(gmail, "get_message", reader),
        ):
            page = await gmail.list_message_refs(
                "in:inbox after:1764000000", max_results=50, page_token="tok-1"
            )

        assert page == MessageRefsPage(ids=("m3", "m2"), next_page_token="tok-2")
        request.assert_awaited_once()
        method, endpoint = request.await_args.args[:2]
        params = request.await_args.kwargs["params"]
        assert (method, endpoint) == ("GET", "/users/me/messages")
        assert params["q"] == "in:inbox after:1764000000"
        assert params["pageToken"] == "tok-1"
        assert params["maxResults"] == 50
        reader.assert_not_awaited()

    async def test_an_internal_page_is_the_provider_s_never_the_agents_ceiling(
        self, gmail: GoogleGmailClient
    ) -> None:
        request = AsyncMock(return_value={})
        with patch.object(gmail, "_make_request", request):
            await gmail.list_message_refs("in:inbox", max_results=MAIL_REFS_PAGE_MAX * 2)

        assert request.await_args.kwargs["params"]["maxResults"] == MAIL_REFS_PAGE_MAX
        assert MAIL_REFS_PAGE_MAX > settings.api_max_items_per_request

    async def test_the_last_page_has_no_token(self, gmail: GoogleGmailClient) -> None:
        with patch.object(gmail, "_make_request", AsyncMock(return_value={})):
            page = await gmail.list_message_refs("in:inbox", max_results=50)
        assert page == MessageRefsPage(ids=(), next_page_token=None)


class TestGraph:
    @pytest.fixture
    def outlook(self) -> MicrosoftOutlookClient:
        client = MicrosoftOutlookClient.__new__(MicrosoftOutlookClient)
        client.user_id = uuid4()  # type: ignore[attr-defined]
        client.api_base_url = MICROSOFT_GRAPH_BASE_URL  # type: ignore[attr-defined]
        return client

    async def test_the_listing_selects_no_word_of_a_message(
        self, outlook: MicrosoftOutlookClient
    ) -> None:
        next_link = f"{MICROSOFT_GRAPH_BASE_URL}/me/mailFolders/inbox/messages?$skip=50"
        outlook._make_request = AsyncMock(  # type: ignore[method-assign]
            return_value={
                "value": [{"id": "AAMk-2"}, {"id": "AAMk-1"}],
                "@odata.nextLink": next_link,
            }
        )

        page = await outlook.list_message_refs("in:inbox after:2026/11/24", max_results=50)

        assert page == MessageRefsPage(ids=("AAMk-2", "AAMk-1"), next_page_token=next_link)
        method, endpoint, params = outlook._make_request.await_args.args[:3]
        assert (method, endpoint) == ("GET", "/me/mailFolders/inbox/messages")
        selected = set(params["$select"].split(","))
        assert "id" in selected
        assert not selected & {"subject", "from", "bodyPreview", "body", "toRecipients"}
        assert "receivedDateTime" in params["$filter"]

    async def test_a_continuation_is_checked_like_the_first_page(
        self, outlook: MicrosoftOutlookClient
    ) -> None:
        next_link = f"{MICROSOFT_GRAPH_BASE_URL}/me/messages?$skip=20"
        unread = {"id": "AAMk-1", "isRead": False, "receivedDateTime": "2026-11-24T09:00:00Z"}
        read = {**unread, "id": "AAMk-2", "isRead": True}
        outlook._make_request_full_url = AsyncMock(  # type: ignore[method-assign]
            return_value={"value": [unread, read]}
        )

        page = await outlook.list_message_refs(
            "report is:unread", max_results=20, page_token=next_link
        )

        assert page.ids == ("AAMk-1",)
        assert outlook._make_request_full_url.await_args.args[:2] == ("GET", next_link)

    async def test_a_token_pointing_elsewhere_is_refused(
        self, outlook: MicrosoftOutlookClient
    ) -> None:
        outlook._make_request_full_url = AsyncMock()  # type: ignore[method-assign]
        with pytest.raises(ValueError, match="page_token"):
            await outlook.list_message_refs(
                "in:inbox", max_results=20, page_token="https://evil.example.com/steal"
            )
        outlook._make_request_full_url.assert_not_awaited()


class _FakeMailBox:
    """An IMAP session holding UIDs: what SEARCH answers, and nothing fetched."""

    def __init__(self, uids: list[str]) -> None:
        self._uids = uids
        self.searched: list[object] = []
        self.fetched = False
        self.folder = MagicMock()
        self.client = MagicMock(untagged_responses={"UIDVALIDITY": [b"7"]})

    def login(self, *_args: object) -> _FakeMailBox:
        return self

    def __call__(self, *_args: object, **_kwargs: object) -> _FakeMailBox:
        return self

    def __enter__(self) -> _FakeMailBox:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def uids(self, criteria: object = "ALL", *_args: object, **_kwargs: object) -> list[str]:
        self.searched.append(criteria)
        return list(self._uids)

    def fetch(self, *_args: object, **_kwargs: object) -> list[object]:
        self.fetched = True
        return []


class TestImap:
    @pytest.fixture
    def apple(self) -> AppleEmailClient:
        credentials = AppleCredentials(
            apple_id="jane@icloud.com", app_password="abcd-efgh-ijkl-mnop"
        )
        return AppleEmailClient(uuid4(), credentials, connector_service=MagicMock())

    async def test_uid_search_alone_newest_first_with_the_ids_the_client_takes(
        self, apple: AppleEmailClient
    ) -> None:
        mailbox = _FakeMailBox(["10", "11", "12", "13", "14"])
        with patch(f"{APPLE_MODULE}.MailBox", mailbox):
            first = await apple.list_message_refs("in:inbox after:2026/11/24", max_results=2)
            second = await apple.list_message_refs(
                "in:inbox after:2026/11/24", max_results=2, page_token=first.next_page_token
            )
            last = await apple.list_message_refs(
                "in:inbox after:2026/11/24", max_results=2, page_token=second.next_page_token
            )

        scope = mailbox_scope(mailbox, "INBOX", "jane@icloud.com")  # type: ignore[arg-type]
        handle = [
            message_handle("INBOX", uid, scope=scope) for uid in ("14", "13", "12", "11", "10")
        ]
        assert first == MessageRefsPage(ids=tuple(handle[:2]), next_page_token=handle[1])
        assert second == MessageRefsPage(ids=tuple(handle[2:4]), next_page_token=handle[3])
        assert last == MessageRefsPage(ids=(handle[4],), next_page_token=None)
        assert not mailbox.fetched
        assert mailbox.searched and "SINCE" in str(mailbox.searched[0]).upper()

    async def test_the_newest_is_the_highest_uid_as_a_number(self, apple: AppleEmailClient) -> None:
        mailbox = _FakeMailBox(["10", "9", "100"])
        with patch(f"{APPLE_MODULE}.MailBox", mailbox):
            page = await apple.list_message_refs("in:inbox", max_results=5)

        scope = mailbox_scope(mailbox, "INBOX", "jane@icloud.com")  # type: ignore[arg-type]
        assert page.ids == tuple(
            message_handle("INBOX", uid, scope=scope) for uid in ("100", "10", "9")
        )

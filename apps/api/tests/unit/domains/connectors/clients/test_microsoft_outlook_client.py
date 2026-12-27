"""Unit tests for MicrosoftOutlookClient (Graph provider for the ``email`` category).

The module shipped with zero coverage while implementing the same
``EmailClientProtocol`` as ``GoogleGmailClient`` and ``AppleEmailClient``. The
risk here is not the HTTP plumbing (``BaseMicrosoftClient._make_request`` is
covered elsewhere) but the **query translation**: Microsoft Graph forbids
combining ``$search`` with ``$orderby`` and with ``$filter``, so a Gmail-style
query silently degrades into a 400 or into unordered results when the
precedence rules regress.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.field_names import (
    FIELD_CACHED_AT,
    FIELD_MAIL_ANSWERED,
    FIELD_MAIL_ANSWERED_AT,
    FIELD_SET_ASIDE_ON_PAGE,
)
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.clients.normalizers.microsoft_email_normalizer import (
    build_graph_recipients,
)
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _outlook_without_a_mail_cache() -> Iterator[None]:
    """These tests read the requests Outlook sends with no cache to share them through: pinned,
    since a loopback Redis is reachable on a workstation and not in CI. The shared reads have
    their own tests (``test_outlook_message_reads.py``, ADR-414)."""
    with patch(
        "src.domains.connectors.clients.microsoft_outlook_client.get_redis_cache",
        AsyncMock(side_effect=ConnectionError("no mail cache in these tests")),
    ):
        yield


# ============================================================================
# FIXTURES
# ============================================================================


@pytest.fixture
def client() -> MicrosoftOutlookClient:
    return MicrosoftOutlookClient(
        user_id=uuid4(),
        credentials=ConnectorCredentials(
            access_token="token",
            refresh_token="refresh",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            token_type="Bearer",
        ),
        connector_service=MagicMock(),
    )


GRAPH_MESSAGE = {
    "id": "AAMk-1",
    "conversationId": "conv-1",
    "subject": "Quarterly report",
    "from": {"emailAddress": {"name": "Bob", "address": "bob@example.com"}},
    "toRecipients": [{"emailAddress": {"name": "Jane", "address": "jane@example.com"}}],
    "bodyPreview": "Here is the report.",
    "receivedDateTime": "2026-07-20T09:00:00Z",
    "isRead": False,
    "hasAttachments": False,
}


def _request(client: MicrosoftOutlookClient, response: dict) -> AsyncMock:
    """Patch ``_make_request`` and hand back the mock for call inspection."""
    mock = AsyncMock(return_value=response)
    client._make_request = mock  # type: ignore[method-assign]
    return mock


# ============================================================================
# RECIPIENT BUILDING
# ============================================================================


class TestBuildRecipients:
    """``build_graph_recipients`` maps a comma-separated header to Graph recipients."""

    def test_splits_and_trims_addresses(self) -> None:
        assert [
            r["emailAddress"]["address"] for r in build_graph_recipients("a@x.com, b@x.com")
        ] == [
            "a@x.com",
            "b@x.com",
        ]

    def test_extracts_address_and_display_name(self) -> None:
        result = build_graph_recipients('"Bob Smith" <bob@example.com>')
        assert result[0]["emailAddress"]["address"] == "bob@example.com"
        assert result[0]["emailAddress"]["name"] == "Bob Smith"

    def test_bare_address_has_an_empty_display_name(self) -> None:
        assert build_graph_recipients("bob@example.com")[0]["emailAddress"]["name"] == ""

    def test_empty_segments_are_dropped(self) -> None:
        assert len(build_graph_recipients("a@example.com,,  ,")) == 1

    def test_empty_string_yields_no_recipients(self) -> None:
        assert build_graph_recipients("") == []

    def test_a_display_name_holding_a_comma_stays_one_recipient(self) -> None:
        result = build_graph_recipients('"Durand, Paul" <paul@example.com>; bob@example.com')
        assert [r["emailAddress"] for r in result] == [
            {"address": "paul@example.com", "name": "Durand, Paul"},
            {"address": "bob@example.com", "name": ""},
        ]

    @pytest.mark.parametrize("field", ["marie@", "Marie", "a@example.com, b@"])
    def test_an_address_that_cannot_be_read_is_refused(self, field: str) -> None:
        with pytest.raises(ValueError):
            build_graph_recipients(field)


# ============================================================================
# SEARCH — Microsoft Graph query-parameter precedence
# ============================================================================


class TestSearchEmails:
    """`$search` / `$orderby` / `$filter` are mutually constrained in Graph."""

    async def test_keyword_query_uses_search_without_orderby(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {"value": [GRAPH_MESSAGE]})

        await client.search_emails("quarterly report", max_results=10)

        _method, _endpoint, params = request.await_args.args
        assert "$search" in params
        assert "$orderby" not in params, "Graph rejects $search combined with $orderby"

    async def test_query_without_folder_operator_still_scopes_to_inbox(
        self, client: MicrosoftOutlookClient
    ) -> None:
        """Parity decision: Gmail and Apple both default to INBOX, Graph does not."""
        request = _request(client, {"value": []})

        await client.search_emails("quarterly report", max_results=10)

        _method, endpoint, _params = request.await_args.args
        assert endpoint == "/me/mailFolders/inbox/messages"

    async def test_plain_listing_orders_by_received_date_desc(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {"value": []})

        await client.search_emails("in:inbox", max_results=10)

        _method, _endpoint, params = request.await_args.args
        assert params["$orderby"] == "receivedDateTime desc"
        assert "$search" not in params

    async def test_folder_operator_routes_to_the_requested_folder(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {"value": []})

        await client.search_emails("in:sent", max_results=10)

        _method, endpoint, _params = request.await_args.args
        assert endpoint == "/me/mailFolders/sentitems/messages"

    async def test_a_search_keeps_its_terms_and_checks_its_page(
        self, client: MicrosoftOutlookClient
    ) -> None:
        """Graph refuses `$search` with `$filter`. The client used to drop the
        SEARCH — the words naming the mail — and list every unread message; it
        now keeps it, checks the read state on the page and says what it set
        aside (RC3.1)."""
        read = {**GRAPH_MESSAGE, "id": "AAMk-2", "isRead": True}
        request = _request(client, {"value": [GRAPH_MESSAGE, read]})

        result = await client.search_emails("is:unread report", max_results=10)

        _method, _endpoint, params = request.await_args.args
        assert params["$search"] == '"report"'
        assert "$filter" not in params
        assert "$orderby" not in params
        assert [message["id"] for message in result["messages"]] == ["AAMk-1"]
        assert result[FIELD_SET_ASIDE_ON_PAGE] == 1

    async def test_a_filter_alone_is_led_by_the_sort_property(
        self, client: MicrosoftOutlookClient
    ) -> None:
        """`isRead eq false` alone with `$orderby` is Graph's `InefficientFilter`."""
        request = _request(client, {"value": [GRAPH_MESSAGE]})

        result = await client.search_emails("is:unread", max_results=10)

        _method, _endpoint, params = request.await_args.args
        assert params["$filter"] == "receivedDateTime ge 1900-01-01T00:00:00Z and isRead eq false"
        assert params["$orderby"] == "receivedDateTime desc"
        assert FIELD_SET_ASIDE_ON_PAGE not in result

    async def test_applies_the_global_volumetry_cap(self, client: MicrosoftOutlookClient) -> None:
        """One message more is asked, which says where the page ends, and never handed."""
        from src.domains.connectors.clients.base_google_client import apply_max_items_limit

        ceiling = apply_max_items_limit(10_000)
        newest = datetime(2026, 7, 20, 9, tzinfo=UTC)
        held = [
            {
                **GRAPH_MESSAGE,
                "id": f"AAMk-{rank}",
                "receivedDateTime": (newest - timedelta(minutes=rank)).isoformat(),
            }
            for rank in range(ceiling + 1)
        ]
        request = _request(client, {"value": held})

        result = await client.search_emails("in:inbox", max_results=10_000)

        _method, _endpoint, params = request.await_args.args
        assert params["$top"] == ceiling + 1
        assert [message["id"] for message in result["messages"]] == [
            message["id"] for message in held[:ceiling]
        ]

    async def test_a_word_search_asks_the_cap_and_no_more(
        self, client: MicrosoftOutlookClient
    ) -> None:
        from src.domains.connectors.clients.base_google_client import apply_max_items_limit

        request = _request(client, {"value": []})

        await client.search_emails("budget", max_results=10_000)

        _method, _endpoint, params = request.await_args.args
        assert params["$top"] == apply_max_items_limit(10_000)

    async def test_normalises_messages_to_the_gmail_shape(
        self, client: MicrosoftOutlookClient
    ) -> None:
        _request(client, {"value": [GRAPH_MESSAGE]})

        result = await client.search_emails("in:inbox", max_results=10)

        assert result["resultSizeEstimate"] is None, "the page size is not a count (ADR-185)"
        message = result["messages"][0]
        assert message["id"] == "AAMk-1"
        assert message["threadId"] == "conv-1"

    async def test_declares_its_freshness_metadata(self, client: MicrosoftOutlookClient) -> None:
        """Every email provider must state whether the payload came from a cache."""
        _request(client, {"value": []})

        result = await client.search_emails("in:inbox", max_results=10)

        assert result["from_cache"] is False
        assert result[FIELD_CACHED_AT] is None


# ============================================================================
# READ
# ============================================================================


class TestGetMessage:
    """Single-message retrieval expands attachments and normalises the payload."""

    async def test_requests_attachment_expansion(self, client: MicrosoftOutlookClient) -> None:
        request = _request(client, {**GRAPH_MESSAGE, "attachments": []})

        await client.get_message("AAMk-1")

        _method, endpoint, params = request.await_args.args
        assert endpoint == "/me/messages/AAMk-1"
        assert "attachments" in params["$expand"]
        assert "replyTo" in params["$select"].split(",")

    async def test_declares_its_freshness_metadata(self, client: MicrosoftOutlookClient) -> None:
        _request(client, {**GRAPH_MESSAGE, "attachments": []})

        message = await client.get_message("AAMk-1")

        assert message["from_cache"] is False
        assert message[FIELD_CACHED_AT] is None


class TestTheMailboxMarkReadWithAMessage:
    """What its own mailbox says of a message — « answered » — read WITH the message (ADR-379).

    No Outlook mailbox can be measured any more, so the request and the answer follow the
    documentation. Microsoft Graph returns a MAPI property that it does not expose as a
    field through ``$expand=singleValueExtendedProperties($filter=id eq '{type} {proptag}')``
    on a message, each entry answered as ``{"id": …, "value": "<string>"}`` (Graph, « Get
    singleValueLegacyExtendedProperty » and « Outlook extended properties overview »); only
    ONE relationship is promised expandable per request (« Use query parameters »), so the
    marked read leaves the files out instead of adding a second expansion.
    ``PidTagLastVerbExecuted`` is tag 0x1081, an integer whose 102 and 103 are a reply to
    the sender and to all, 104 a forward; ``PidTagLastVerbExecutionTime`` is tag 0x1082,
    the UTC instant of that verb ([MS-OXOMSG] 2.2.1.14, [MS-OXPROPS]).
    """

    EXPAND = (
        "singleValueExtendedProperties($filter=id eq 'Integer 0x1081' or id eq 'SystemTime 0x1082')"
    )

    @staticmethod
    def _answer(*properties: tuple[str, str]) -> dict:
        """A message as ``GET /me/messages/{id}`` answers it, expanded as asked."""
        return {
            "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#users('me')/messages/$entity",
            "@odata.etag": 'W/"CQAAABYAAACY4MQpaFz9SbqUDe4+bs88AACbyS4H"',
            **GRAPH_MESSAGE,
            "body": {"contentType": "html", "content": "<p>Here is the report.</p>"},
            "singleValueExtendedProperties": [
                {"id": name, "value": value} for name, value in properties
            ],
        }

    async def test_it_asks_for_the_mark_alone_and_leaves_the_files_out(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, self._answer())

        await client.get_message("AAMk-1", mailbox_mark=True)

        _method, endpoint, params = request.await_args.args
        assert endpoint == "/me/messages/AAMk-1"
        assert params["$expand"] == self.EXPAND
        assert "attachments" not in params["$select"].split(",")
        assert {"body", "bodyPreview", "conversationId"} <= set(params["$select"].split(","))

    @pytest.mark.parametrize("verb", ["102", "103"])
    async def test_a_reply_is_an_answer_dated_by_the_mailbox(
        self, client: MicrosoftOutlookClient, verb: str
    ) -> None:
        _request(
            client,
            self._answer(("Integer 0x1081", verb), ("SystemTime 0x1082", "2026-11-10T13:40:00Z")),
        )

        message = await client.get_message("AAMk-1", mailbox_mark=True)

        assert message[FIELD_MAIL_ANSWERED] is True
        assert message[FIELD_MAIL_ANSWERED_AT] == "1794318000000"

    @pytest.mark.parametrize(
        "properties",
        [
            (),  # nothing was ever done with the message
            (("Integer 0x1081", "104"), ("SystemTime 0x1082", "2026-11-10T13:40:00Z")),  # forwarded
            (("SystemTime 0x1082", "2026-11-10T13:40:00Z"),),  # a time with no verb
        ],
    )
    async def test_anything_else_is_no_answer(
        self, client: MicrosoftOutlookClient, properties: tuple[tuple[str, str], ...]
    ) -> None:
        _request(client, self._answer(*properties))

        message = await client.get_message("AAMk-1", mailbox_mark=True)

        assert FIELD_MAIL_ANSWERED not in message and FIELD_MAIL_ANSWERED_AT not in message

    async def test_the_whole_message_is_read_as_any_other_read_gives_it(
        self, client: MicrosoftOutlookClient
    ) -> None:
        """The marked read is the message a proof is found in AND read again from: its
        text must be the text the ordinary read gives."""
        whole = {**GRAPH_MESSAGE, "body": {"contentType": "html", "content": "<p>The report.</p>"}}
        _request(client, {**whole, "attachments": []})
        ordinary = await client.get_message("AAMk-1")
        _request(client, {**whole, "singleValueExtendedProperties": []})
        marked = await client.get_message("AAMk-1", mailbox_mark=True)

        for field in ("id", "threadId", "subject", "from", "to", "internalDate", "body", "snippet"):
            assert marked[field] == ordinary[field], field

    async def test_an_ordinary_read_asks_for_no_mark(self, client: MicrosoftOutlookClient) -> None:
        request = _request(client, {**GRAPH_MESSAGE, "attachments": []})

        await client.get_message("AAMk-1")

        assert "singleValueExtendedProperties" not in request.await_args.args[2]["$expand"]


# ============================================================================
# WRITE OPERATIONS
# ============================================================================


class TestSendEmail:
    """``/me/sendMail`` body construction."""

    async def test_builds_all_recipient_buckets(self, client: MicrosoftOutlookClient) -> None:
        request = _request(client, {})

        await client.send_email(
            to="bob@example.com",
            subject="Hello",
            body="Body",
            cc="carol@example.com",
            bcc="dave@example.com",
            is_html=False,
        )

        message = request.await_args.kwargs["json_data"]["message"]
        assert message["toRecipients"][0]["emailAddress"]["address"] == "bob@example.com"
        assert message["ccRecipients"][0]["emailAddress"]["address"] == "carol@example.com"
        assert message["bccRecipients"][0]["emailAddress"]["address"] == "dave@example.com"
        assert message["body"]["contentType"] == "text"

    async def test_html_flag_switches_the_content_type(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {})

        await client.send_email(to="bob@example.com", subject="Hi", body="<p>x</p>", is_html=True)

        assert request.await_args.kwargs["json_data"]["message"]["body"]["contentType"] == "html"

    async def test_omits_empty_recipient_buckets(self, client: MicrosoftOutlookClient) -> None:
        request = _request(client, {})

        await client.send_email(to="bob@example.com", subject="Hi", body="x")

        message = request.await_args.kwargs["json_data"]["message"]
        assert "ccRecipients" not in message
        assert "bccRecipients" not in message


class TestReplyEmail:
    """Reply routes to the Graph ``reply`` / ``replyAll`` actions."""

    async def test_simple_reply_targets_the_reply_action(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {})

        await client.reply_email("AAMk-1", "Thanks", reply_all=False)

        _method, endpoint = request.await_args.args
        assert endpoint == "/me/messages/AAMk-1/reply"
        assert request.await_args.kwargs["json_data"] == {"comment": "Thanks"}

    async def test_reply_all_targets_the_reply_all_action(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {})

        await client.reply_email("AAMk-1", "Thanks", reply_all=True)

        _method, endpoint = request.await_args.args
        assert endpoint.endswith("/replyAll")

    async def test_recipient_override_is_forwarded_to_graph(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {})

        await client.reply_email("AAMk-1", "Thanks", to="erin@example.com")

        payload = request.await_args.kwargs["json_data"]
        assert payload["message"]["toRecipients"][0]["emailAddress"]["address"] == (
            "erin@example.com"
        )


class TestForwardEmail:
    """Forward passes recipients and the optional comment."""

    async def test_forwards_with_comment_and_cc(self, client: MicrosoftOutlookClient) -> None:
        request = _request(client, {})

        await client.forward_email(
            "AAMk-1", to="erin@example.com", body="FYI", cc="carol@example.com"
        )

        _method, endpoint = request.await_args.args
        payload = request.await_args.kwargs["json_data"]
        assert endpoint == "/me/messages/AAMk-1/forward"
        assert payload["comment"] == "FYI"
        cc = payload["message"]["ccRecipients"]
        assert cc[0]["emailAddress"]["address"] == "carol@example.com"

    async def test_omits_comment_when_no_body_is_given(
        self, client: MicrosoftOutlookClient
    ) -> None:
        request = _request(client, {})

        await client.forward_email("AAMk-1", to="erin@example.com")

        assert "comment" not in request.await_args.kwargs["json_data"]


class TestTrashEmail:
    """Trash moves the message to the Deleted Items well-known folder."""

    async def test_moves_to_deleted_items(self, client: MicrosoftOutlookClient) -> None:
        request = _request(client, {})

        result = await client.trash_email("AAMk-1")

        _method, endpoint = request.await_args.args
        assert endpoint == "/me/messages/AAMk-1/move"
        assert request.await_args.kwargs["json_data"] == {"destinationId": "deleteditems"}
        assert result["labelIds"] == ["TRASH"]


# ============================================================================
# LABELS (FOLDERS)
# ============================================================================


class TestListLabels:
    """Mail folders are exposed as the Gmail-style label mapping."""

    async def test_well_known_folders_are_renamed_to_gmail_labels(
        self, client: MicrosoftOutlookClient
    ) -> None:
        """Tools reason in Gmail label vocabulary whatever the active provider."""
        _request(
            client,
            {
                "value": [
                    {"id": "inbox-id", "displayName": "Inbox"},
                    {"id": "sent-id", "displayName": "Sent Items"},
                ]
            },
        )

        labels = await client.list_labels()

        assert labels["inbox-id"] == "INBOX"
        assert labels["sent-id"] == "SENT"

    async def test_custom_folder_keeps_its_display_name(
        self, client: MicrosoftOutlookClient
    ) -> None:
        _request(client, {"value": [{"id": "cust-id", "displayName": "Clients 2026"}]})

        assert await client.list_labels() == {"cust-id": "Clients 2026"}

    async def test_empty_mailbox_yields_no_labels(self, client: MicrosoftOutlookClient) -> None:
        _request(client, {"value": []})

        assert await client.list_labels() == {}

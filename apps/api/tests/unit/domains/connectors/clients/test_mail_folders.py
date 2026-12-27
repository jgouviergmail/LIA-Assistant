"""A folder a mail query names is read where the mailbox keeps it, or refused.

Three defects of one family (2026-10-13): Outlook read the INBOX for
``label:<a folder of the person's own>`` — its query knew the well-known
folders alone —; iCloud's ``in:trash`` asked for a folder named « Trash »
while iCloud keeps its trash in « Deleted Messages »; and a name iCloud did not
have failed as an internal error. A search read in the wrong folder answers
another question, and an empty one says « nothing » about a folder nobody
read: a system location is found by its ROLE, a folder of the person's own by
its name whatever its case (or its path), and a name nothing matches is
REFUSED with the folders that exist.
"""

from __future__ import annotations

from collections.abc import Iterator
from email.message import EmailMessage
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.clients.mail_folders import (
    MailFolder,
    MailFolderAmbiguousError,
    MailFolderNotFoundError,
    find_mail_folder,
    mail_folders_named,
)
from src.domains.connectors.clients.mailbox_drafts import MailboxFolderUnavailableError
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.clients.normalizers.graph_mail_query import graph_mail_query
from src.domains.connectors.schemas import AppleCredentials, ConnectorCredentials
from tests.unit.domains.connectors.clients.imap_fakes import FakeImap, FolderInfo

pytestmark = pytest.mark.unit

_TREE = (
    MailFolder("id-inbox", "Inbox", "Inbox"),
    MailFolder("id-inbox-bills", "Inbox/Factures", "Factures"),
    MailFolder("id-trips", "Voyages", "Voyages"),
)


class TestFindingAFolder:
    def test_by_its_name_whatever_its_case(self) -> None:
        assert find_mail_folder(_TREE, "voyages").folder_id == "id-trips"

    def test_a_nested_folder_by_its_own_name(self) -> None:
        assert find_mail_folder(_TREE, "Factures").folder_id == "id-inbox-bills"

    def test_by_its_path(self) -> None:
        assert find_mail_folder(_TREE, "inbox/factures").folder_id == "id-inbox-bills"

    def test_two_folders_of_one_name_are_refused_with_their_paths(self) -> None:
        tree = (*_TREE, MailFolder("id-project-bills", "Projets/Factures", "Factures"))

        with pytest.raises(MailFolderAmbiguousError) as refused:
            find_mail_folder(tree, "Factures")

        assert refused.value.candidates == ("Inbox/Factures", "Projets/Factures")
        assert find_mail_folder(tree, "Projets/Factures").folder_id == "id-project-bills"

    def test_a_name_nothing_matches_is_refused_with_the_folders_that_exist(self) -> None:
        with pytest.raises(MailFolderNotFoundError) as refused:
            find_mail_folder(_TREE, "Impôts")

        assert refused.value.requested == "Impôts"
        assert refused.value.available == ("Inbox", "Inbox/Factures", "Voyages")
        assert refused.value.complete is True

    def test_a_listing_cut_short_says_so(self) -> None:
        with pytest.raises(MailFolderNotFoundError) as refused:
            find_mail_folder(_TREE, "Impôts", complete=False)

        assert refused.value.complete is False

    def test_every_folder_of_a_name_is_named_where_one_is_chosen(self) -> None:
        """An exclusion keeps them all; a folder read must be one (``find_mail_folder``)."""
        tree = (*_TREE, MailFolder("id-project-bills", "Projets/Factures", "Factures"))

        assert [f.folder_id for f in mail_folders_named(tree, "factures")] == [
            "id-inbox-bills",
            "id-project-bills",
        ]
        assert [f.folder_id for f in mail_folders_named(tree, "Projets/Factures")] == [
            "id-project-bills"
        ]
        assert mail_folders_named(tree, "Impôts") == []


class TestTheGraphQueryNamesTheFolder:
    @pytest.mark.parametrize("text", ["label:Factures", "in:Factures", 'label:"Factures"'])
    def test_a_folder_of_the_person_s_own_is_named_for_the_client(self, text: str) -> None:
        assert graph_mail_query(text).folder_name == "Factures"

    @pytest.mark.parametrize(
        ("text", "folder"), [("in:trash", "deleteditems"), ("label:SENT", "sentitems")]
    )
    def test_a_well_known_folder_is_routed_without_a_lookup(self, text: str, folder: str) -> None:
        query = graph_mail_query(text)

        assert query.folder == folder
        assert query.folder_name is None

    def test_the_star_is_a_condition_never_a_folder(self) -> None:
        assert graph_mail_query("label:starred").folder_name is None


def _graph_folder(folder_id: str, name: str, children: int = 0) -> dict[str, Any]:
    return {"id": folder_id, "displayName": name, "childFolderCount": children}


class _Graph:
    """Graph's folder listing and a mail listing, by endpoint."""

    def __init__(self, tree: dict[str, list[dict[str, Any]]]) -> None:
        self.tree = tree
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, method: str, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((endpoint, params))
        if endpoint.endswith("/messages"):
            return {"value": []}
        return {"value": self.tree.get(endpoint, [])}


@pytest.fixture
def outlook() -> MicrosoftOutlookClient:
    from datetime import UTC, datetime, timedelta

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


_MAILBOX = {
    "/me/mailFolders": [
        _graph_folder("inbox-id", "Inbox", children=1),
        _graph_folder("archive-id", "Archive"),
    ],
    "/me/mailFolders/inbox-id/childFolders": [_graph_folder("bills-id", "Factures")],
}


class TestOutlookReadsTheFolderNamed:
    async def test_a_nested_folder_of_the_person_s_own_is_read_where_it_is(
        self, outlook: MicrosoftOutlookClient
    ) -> None:
        graph = _Graph(_MAILBOX)
        outlook._make_request = graph  # type: ignore[method-assign]

        await outlook.search_emails("label:factures is:unread", max_results=10)

        endpoint, params = graph.calls[-1]
        assert endpoint == "/me/mailFolders/bills-id/messages"
        assert "isRead eq false" in params["$filter"]

    async def test_a_folder_nobody_has_is_refused_never_read_in_the_inbox(
        self, outlook: MicrosoftOutlookClient
    ) -> None:
        graph = _Graph(_MAILBOX)
        outlook._make_request = graph  # type: ignore[method-assign]

        with pytest.raises(MailFolderNotFoundError) as refused:
            await outlook.search_emails("label:Impôts", max_results=10)

        assert refused.value.available == ("Inbox", "Archive", "Inbox/Factures")
        assert not any(endpoint.endswith("/messages") for endpoint, _ in graph.calls)

    async def test_the_walk_reads_no_more_folders_than_a_request_may_and_says_so(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "outlook_mail_folders_walk_max", 2)
        graph = _Graph(_MAILBOX)
        outlook._make_request = graph  # type: ignore[method-assign]

        with pytest.raises(MailFolderNotFoundError) as refused:
            await outlook.search_emails("label:Factures", max_results=10)

        assert refused.value.complete is False
        assert len(refused.value.available) <= 2

    async def test_a_well_known_folder_needs_no_listing(
        self, outlook: MicrosoftOutlookClient
    ) -> None:
        graph = _Graph(_MAILBOX)
        outlook._make_request = graph  # type: ignore[method-assign]

        await outlook.search_emails("in:trash", max_results=10)

        assert [endpoint for endpoint, _ in graph.calls] == [
            "/me/mailFolders/deleteditems/messages"
        ]


class _WholeMailbox(_Graph):
    """A mailbox whose every folder ``/me/messages`` reads, two of them found by their role."""

    def __init__(
        self, messages: list[dict[str, Any]], *, trash: bool = True, sent: bool = True
    ) -> None:
        super().__init__(_MAILBOX)
        self.messages = messages
        self.known = {"deleteditems": trash and "trash-id", "sentitems": sent and "sent-id"}

    async def __call__(self, method: str, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        if endpoint == "/me/messages":
            self.calls.append((endpoint, params))
            return {"value": self.messages}
        role = endpoint.rsplit("/", 1)[-1]
        if role in self.known:
            self.calls.append((endpoint, params))
            if not self.known[role]:
                raise ConnectorAPIError("microsoft_outlook", 404, "absent")
            return {"id": self.known[role]}
        return await super().__call__(method, endpoint, params)


def _found(subject: str, folder_id: str) -> dict[str, Any]:
    return {
        "id": f"id-{subject}",
        "subject": subject,
        "parentFolderId": folder_id,
        "receivedDateTime": "2026-12-01T09:00:00Z",
        "isRead": True,
    }


class TestOutlookReadsTheWholeMailbox:
    """« in:anywhere »: every folder, the folders the query excludes set aside on the page."""

    async def test_every_folder_is_read_and_the_trash_set_aside(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        graph = _WholeMailbox([_found("archived", "archive-id"), _found("deleted", "trash-id")])
        monkeypatch.setattr(outlook, "_make_request", graph)

        page = await outlook.search_emails("from:paul in:anywhere -in:trash", max_results=10)

        *folders, listing = [endpoint for endpoint, _ in graph.calls]
        assert set(folders) == {"/me/mailFolders/deleteditems", "/me/mailFolders/sentitems"}
        assert (len(folders), listing) == (2, "/me/messages")
        assert [message["subject"] for message in page["messages"]] == ["archived"]
        assert page["set_aside_on_page"] == 1
        assert "parentFolderId" in graph.calls[-1][1]["$select"]

    async def test_a_folder_of_the_person_s_own_it_excludes_is_found_by_its_name(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        graph = _WholeMailbox([_found("bill", "bills-id"), _found("trip", "archive-id")])
        monkeypatch.setattr(outlook, "_make_request", graph)

        page = await outlook.search_emails("in:anywhere -label:factures", max_results=10)

        assert [message["subject"] for message in page["messages"]] == ["trip"]

    async def test_a_folder_the_mailbox_lacks_holds_nothing_to_set_aside(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        graph = _WholeMailbox([_found("kept", "archive-id")], trash=False)
        monkeypatch.setattr(outlook, "_make_request", graph)

        page = await outlook.search_emails("in:anywhere -in:trash -label:Impôts", max_results=10)

        assert [message["subject"] for message in page["messages"]] == ["kept"]
        assert "set_aside_on_page" not in page

    async def test_an_excluded_folder_beyond_a_cut_listing_is_refused(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A folder it could not see might hold the very mail excluded: never served."""
        monkeypatch.setattr(settings, "outlook_mail_folders_walk_max", 2)
        graph = _WholeMailbox([_found("kept", "archive-id")])
        monkeypatch.setattr(outlook, "_make_request", graph)

        with pytest.raises(MailFolderNotFoundError) as refused:
            await outlook.search_emails("in:anywhere -label:Factures", max_results=10)

        assert refused.value.complete is False
        assert "/me/messages" not in [endpoint for endpoint, _ in graph.calls]

    async def test_a_listing_of_ids_sets_the_same_folders_aside(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        graph = _WholeMailbox([_found("archived", "archive-id"), _found("deleted", "trash-id")])
        monkeypatch.setattr(outlook, "_make_request", graph)

        page = await outlook.list_message_refs("in:anywhere -in:trash", max_results=10)

        assert page.ids == ("id-archived",)
        assert "parentFolderId" in graph.calls[-1][1]["$select"]
        # Ids say nothing of who wrote: the Sent folder is not asked for.
        assert "/me/mailFolders/sentitems" not in [endpoint for endpoint, _ in graph.calls]

    async def test_each_message_says_whether_the_person_sent_it(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gmail says it on every message; Graph by the folder the message sits in (ADR-412)."""
        graph = _WholeMailbox([_found("mine", "sent-id"), _found("theirs", "archive-id")])
        monkeypatch.setattr(outlook, "_make_request", graph)

        page = await outlook.search_emails("in:anywhere", max_results=10)

        said = {message["subject"]: message["labelIds"] for message in page["messages"]}
        assert said == {"mine": ["SENT"], "theirs": []}

    async def test_a_mailbox_that_never_sent_anything_says_nobody_did(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        graph = _WholeMailbox([_found("theirs", "archive-id")], sent=False)
        monkeypatch.setattr(outlook, "_make_request", graph)

        page = await outlook.search_emails("in:anywhere", max_results=10)

        assert [message["labelIds"] for message in page["messages"]] == [[]]

    async def test_a_folder_is_asked_once_however_many_pages_are_read(
        self, outlook: MicrosoftOutlookClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A folder keeps its id, and a reader that wants a number may read many pages."""
        graph = _WholeMailbox([_found("archived", "archive-id")])
        monkeypatch.setattr(outlook, "_make_request", graph)

        for _page in range(3):
            await outlook.search_emails("in:anywhere -in:trash", max_results=10)

        asked = [endpoint for endpoint, _ in graph.calls if endpoint != "/me/messages"]
        assert sorted(asked) == ["/me/mailFolders/deleteditems", "/me/mailFolders/sentitems"]


def _mail(subject: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Paul <paul@example.com>"
    message["To"] = "jane@icloud.com"
    message["Subject"] = subject
    message["Message-ID"] = f"<{subject.replace(' ', '-')}@example.com>"
    message["Date"] = "Tue, 13 Oct 2026 09:00:00 +0000"
    message.set_content(f"{subject} body.")
    return message


@pytest.fixture
def imap() -> FakeImap:
    imap = FakeImap()
    imap.store["Factures"] = {}
    imap.put("INBOX", _mail("Inbox mail"))
    imap.put("Deleted Messages", _mail("Trashed mail"))
    imap.put("Factures", _mail("A bill"))
    return imap


@pytest.fixture
def icloud(imap: FakeImap) -> Iterator[AppleEmailClient]:
    instance = AppleEmailClient(
        user_id=uuid4(),
        credentials=AppleCredentials(apple_id="jane@icloud.com", app_password="abcd-efgh-ijkl"),
        connector_service=MagicMock(),
    )
    breaker = MagicMock(check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock())
    redis = MagicMock(get=AsyncMock(return_value=None), set=AsyncMock())
    client_module = "src.domains.connectors.clients.apple_email_client"
    with (
        patch(f"{client_module}.MailBox", imap),
        patch(f"{client_module}.get_redis_session", AsyncMock(return_value=redis)),
        patch.object(instance, "_rate_limit", AsyncMock()),
        patch.object(instance, "_get_circuit_breaker", MagicMock(return_value=breaker)),
    ):
        yield instance


async def _subjects(client: AppleEmailClient, query: str) -> list[str]:
    listing = await client.search_emails(query, max_results=5, use_cache=False)
    return [str(message["subject"]) for message in listing["messages"]]


class TestICloudReadsTheFolderNamed:
    async def test_the_trash_is_found_by_its_role(self, icloud: AppleEmailClient) -> None:
        assert await _subjects(icloud, "in:trash") == ["Trashed mail"]

    async def test_a_server_that_flags_nothing_is_read_by_its_known_names(
        self, icloud: AppleEmailClient, imap: FakeImap
    ) -> None:
        imap.folder.list.side_effect = lambda: [FolderInfo(name, ()) for name in imap.store]

        assert await _subjects(icloud, "in:trash") == ["Trashed mail"]

    async def test_a_folder_of_the_person_s_own_is_found_whatever_its_case(
        self, icloud: AppleEmailClient
    ) -> None:
        assert await _subjects(icloud, "label:factures") == ["A bill"]

    async def test_a_name_nothing_matches_is_refused_with_the_folders_that_exist(
        self, icloud: AppleEmailClient
    ) -> None:
        with pytest.raises(MailFolderNotFoundError) as refused:
            await _subjects(icloud, "label:Impôts")

        assert "Factures" in refused.value.available

    async def test_a_system_folder_the_server_lacks_is_refused(
        self, icloud: AppleEmailClient
    ) -> None:
        with pytest.raises(MailboxFolderUnavailableError):
            await _subjects(icloud, "in:archive")

    async def test_the_star_is_a_flag_never_a_folder(
        self, icloud: AppleEmailClient, imap: FakeImap
    ) -> None:
        """Graph reads ``label:starred`` as the flag: IMAP selected a folder « starred »."""
        imap.put("INBOX", _mail("Starred mail"), flags=("\\Flagged",))

        assert await _subjects(icloud, "label:starred") == ["Starred mail"]


def test_an_exception_s_text_never_carries_the_person_s_folder_name() -> None:
    """A folder is the person's own label; an exception's text reaches the logs."""
    with pytest.raises(MailFolderNotFoundError) as refused:
        find_mail_folder(_TREE, "Dossier médical")

    assert "médical" not in str(refused.value)
    assert refused.value.requested == "Dossier médical"


class TestExcludingTheFolderReadIsRefused:
    """``-in:inbox`` means « everywhere but the inbox » to Gmail; a search that
    reads ONE folder cannot serve it, and reading that very folder answered the
    opposite of the question. It is refused before anything is read."""

    async def test_on_outlook(self, outlook: MicrosoftOutlookClient) -> None:
        graph = _Graph(_MAILBOX)
        outlook._make_request = graph  # type: ignore[method-assign]

        with pytest.raises(ValueError, match="excludes the folder it reads"):
            await outlook.search_emails("-in:inbox", max_results=10)

        assert graph.calls == []

    async def test_on_icloud(self, icloud: AppleEmailClient, imap: FakeImap) -> None:
        with pytest.raises(ValueError, match="excludes the folder it reads"):
            await _subjects(icloud, "in:trash -in:trash")

        assert imap.sessions == 0


async def test_outlook_lists_who_is_in_copy_so_a_negation_can_read_it(
    outlook: MicrosoftOutlookClient,
) -> None:
    graph = _Graph(_MAILBOX)
    outlook._make_request = graph  # type: ignore[method-assign]

    await outlook.search_emails("-cc:alice", max_results=10)

    _endpoint, params = graph.calls[-1]
    assert "ccRecipients" in params["$select"].split(",")

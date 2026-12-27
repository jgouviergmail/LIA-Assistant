"""An iCloud listing goes on from the last message listed, never from a place in the folder.

IMAP has no cursor, and the client handed out an offset into the newest-first listing: what the
person archived between two pages hid as many messages from the next one, without a word
(2026-12-25). A UID never changes in a folder and only grows (RFC 3501 §2.3.1.1), so the token
is now the id of the last message a page listed, and the next page is what lies below it.

The three listings of the client share that rule, and each is run here: a search, the ids a
query lists, the drafts. What a session is asked is proven on the wire
(``test_mail_evidence_on_mailboxes``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Final
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.field_names import FIELD_MAILBOX_DRAFT_ID
from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.clients.normalizers.imap_handles import read_message_handle
from src.domains.connectors.schemas import AppleCredentials
from tests.unit.domains.connectors.clients.imap_fakes import FakeImap

pytestmark = pytest.mark.unit

_CLIENTS: Final = "src.domains.connectors.clients"
#: The modules that open a session, each by its own name for the library's mailbox.
_SESSIONS: Final = ("apple_email_client", "apple_mail_refs", "apple_drafts_mixin")

#: A page: the ids it lists, and the token of the next one.
_Page = tuple[list[str], str | None]


async def _search(client: AppleEmailClient, size: int, token: str | None) -> _Page:
    page = await client.search_emails(
        "in:inbox", max_results=size, use_cache=False, page_token=token, headers_only=True
    )
    return [message["id"] for message in page["messages"]], page["next_page_token"]


async def _ids(client: AppleEmailClient, size: int, token: str | None) -> _Page:
    page = await client.list_message_refs("in:inbox", max_results=size, page_token=token)
    return list(page.ids), page.next_page_token


async def _drafts(client: AppleEmailClient, size: int, token: str | None) -> _Page:
    page = await client.list_drafts(max_results=size, page_token=token)
    return [draft[FIELD_MAILBOX_DRAFT_ID] for draft in page["messages"]], page["next_page_token"]


@dataclass(frozen=True, slots=True)
class _Listing:
    """One of the client's listings, and the folder it reads here."""

    folder: str
    read: Callable[[AppleEmailClient, int, str | None], Awaitable[_Page]]


_SEARCH, _IDS, _DRAFTS = (
    _Listing("INBOX", _search),
    _Listing("INBOX", _ids),
    _Listing("Drafts", _drafts),
)
every_listing = pytest.mark.parametrize(
    "listing",
    [
        pytest.param(_SEARCH, id="search"),
        pytest.param(_IDS, id="ids"),
        pytest.param(_DRAFTS, id="drafts"),
    ],
)
#: The listings that read the messages they found: the ids are read from the search alone.
every_fetch = pytest.mark.parametrize(
    "listing", [pytest.param(_SEARCH, id="search"), pytest.param(_DRAFTS, id="drafts")]
)


@pytest.fixture
def imap() -> FakeImap:
    return FakeImap()


@pytest.fixture
def client(imap: FakeImap) -> Iterator[AppleEmailClient]:
    instance = AppleEmailClient(
        user_id=uuid4(),
        credentials=AppleCredentials(apple_id="jane@icloud.com", app_password="abcd-efgh"),
        connector_service=MagicMock(),
    )
    breaker = MagicMock(check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock())
    sessions = [patch(f"{_CLIENTS}.{module}.MailBox", imap) for module in _SESSIONS]
    for session in sessions:
        session.start()
    with (
        patch.object(instance, "_rate_limit", AsyncMock()),
        patch.object(instance, "_get_circuit_breaker", MagicMock(return_value=breaker)),
        patch("asyncio.sleep", AsyncMock()),
    ):
        yield instance
    for session in sessions:
        session.stop()


def _received(imap: FakeImap, folder: str, how_many: int = 1) -> list[str]:
    """That many messages more in a folder; their UIDs, the oldest first."""
    uids = []
    for _ in range(how_many):
        message = EmailMessage()
        message["From"], message["To"] = "Paul <paul@example.com>", "jane@icloud.com"
        message["Subject"], message["Date"] = "Budget", "Tue, 08 Dec 2026 09:00:00 +0000"
        message.set_content("Words.")
        uids.append(imap.put(folder, message))
    return uids


def _uid(message_id: str) -> str:
    location = read_message_handle(message_id.removeprefix("d."))
    assert location is not None
    return location.uid


@every_listing
class TestTheNextPage:
    async def test_what_left_the_folder_hides_none_of_what_follows(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        newest_first = _received(imap, listing.folder, 7)[::-1]
        listed: list[str] = []
        token: str | None = None

        for _ in newest_first:
            page, token = await listing.read(client, 2, token)
            listed += [_uid(message) for message in page]
            for message in page:
                del imap.store[listing.folder][_uid(message)]
            if token is None:
                break

        assert listed == newest_first

    async def test_what_arrives_repeats_none_of_what_was_listed(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        newest_first = _received(imap, listing.folder, 4)[::-1]
        first, token = await listing.read(client, 2, None)
        _received(imap, listing.folder, 3)

        rest, end = await listing.read(client, 2, token)

        assert [_uid(message) for message in [*first, *rest]] == newest_first
        assert end is None

    async def test_the_page_that_ends_the_folder_names_no_next_one(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        """A full page was read as « there is more », and the next one came back empty."""
        _received(imap, listing.folder, 2)

        page, token = await listing.read(client, 2, None)

        assert (len(page), token) == (2, None)

    async def test_the_highest_number_is_the_newest_however_it_is_written(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        for uid in ("9", "10", "100"):
            _received(imap, listing.folder)
            imap.store[listing.folder][uid] = imap.store[listing.folder].popitem()[1]

        first, token = await listing.read(client, 2, None)
        rest, _end = await listing.read(client, 2, token)

        assert [_uid(message) for message in [*first, *rest]] == ["100", "10", "9"]

    async def test_what_lies_below_the_last_message_alone_is_read(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        """Nothing is left there: the library, handed no number, would search the folder again
        and tell its newest messages as the next ones."""
        oldest, _newer = _received(imap, listing.folder, 2)
        page, _end = await listing.read(client, 2, None)
        (last,) = [message for message in page if _uid(message) == oldest]

        assert await listing.read(client, 2, last.removeprefix("d.")) == ([], None)


@every_fetch
async def test_a_message_gone_between_the_search_and_its_read_does_not_end_the_listing(
    client: AppleEmailClient, imap: FakeImap, listing: _Listing, monkeypatch: pytest.MonkeyPatch
) -> None:
    oldest, _second, third, newest = _received(imap, listing.folder, 4)
    searched = imap.uids

    def _then_one_leaves(*args: Any, **kwargs: Any) -> list[str]:
        found = searched(*args, **kwargs)
        imap.store[listing.folder].pop(newest, None)
        return found

    monkeypatch.setattr(imap, "uids", _then_one_leaves)

    first, token = await listing.read(client, 2, None)
    rest, end = await listing.read(client, 2, token)

    assert [_uid(message) for message in first] == [third]
    assert _uid(rest[-1]) == oldest and len(rest) == 2
    assert end is None


@every_fetch
async def test_a_message_listed_stays_unread(
    client: AppleEmailClient, imap: FakeImap, listing: _Listing
) -> None:
    (uid,) = _received(imap, listing.folder)

    page, _end = await listing.read(client, 2, None)

    _raw, flags = imap.store[listing.folder][uid]
    assert [_uid(message) for message in page] == [uid]
    assert "\\Seen" not in flags


@every_listing
class TestATokenThatIsNotOne:
    """A token travels through a model. One that names no place to go on from was read as page
    one, and the same messages were told as the next ones."""

    @pytest.mark.parametrize(
        "token",
        [
            "2",
            "abc",
            "101.5f2b8a9c0d1e",
            f"101.5f2b8a9c0d1e.{'0' * 31}",
            f"0.{'a' * 12}.{'0' * 32}",
        ],
        ids=["an offset of before", "words", "no account", "copied short", "no such number"],
    )
    async def test_it_is_refused_before_any_session(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing, token: str
    ) -> None:
        _received(imap, listing.folder, 3)

        with pytest.raises(ValueError, match="page_token"):
            await listing.read(client, 2, token)

        assert imap.sessions == 0

    async def test_a_folder_rebuilt_since_is_not_read_from_its_old_numbers(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        """RFC 3501: a new UIDVALIDITY numbers the messages anew."""
        _received(imap, listing.folder, 4)
        _page, token = await listing.read(client, 2, None)
        imap.uid_validity[listing.folder] = 2

        with pytest.raises(ValueError, match="page_token"):
            await listing.read(client, 2, token)

    async def test_nor_is_another_folder(
        self, client: AppleEmailClient, imap: FakeImap, listing: _Listing
    ) -> None:
        _received(imap, listing.folder, 4)
        _received(imap, "Sent Messages", 4)
        elsewhere = await client.search_emails(
            "in:sent", max_results=2, use_cache=False, headers_only=True
        )

        with pytest.raises(ValueError, match="page_token"):
            await listing.read(client, 2, elsewhere["next_page_token"])

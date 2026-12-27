"""An Outlook listing sorted by date goes on from an instant, never from a place in the list.

Graph continues a listing by a link that counts places (``$skip``): what the person archived
between two pages hid as many messages from the next one, without a word (2026-12-25). A page
of a dated listing is now a range of seconds, and its token the instant the rest came before.
Two listings have no such instant — a word search, and one second holding more messages than a
page — and keep Graph's link: the page says it counts places, and whoever goes on from it later
reads again where it stood (``connectors/readable_mail``).

Three listings share the rule: a search, the ids a query lists, the drafts. What each request
may ask of Graph is held by the simulated mailbox (``tests/helpers/mail_providers``), under the
constraints Graph documents.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final
from unittest.mock import AsyncMock

import pytest

from src.core.constants import MICROSOFT_GRAPH_BASE_URL
from src.core.field_names import FIELD_MAILBOX_DRAFT_ID, FIELD_PAGE_TOKEN_COUNTS_PLACES
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from tests.helpers.mail_providers import Mail, MailServer, open_mailbox

pytestmark = pytest.mark.unit

#: More pages than any listing of these tests has: a loop past it never ends.
_NEVER_ENDS: Final = 50


@dataclass(frozen=True, slots=True)
class _Page:
    """What a listing answered.

    Attributes:
        ids: The messages, by the ids the mailbox gives them.
        token: The next page's token.
        by_place: Whether the page says its token counts places; None where it cannot.
    """

    ids: list[str]
    token: str | None
    by_place: bool | None


async def _search(
    client: MicrosoftOutlookClient, size: int, token: str | None, query: str
) -> _Page:
    page = await client.search_emails(
        query, max_results=size, use_cache=False, page_token=token, headers_only=True
    )
    return _Page(
        [message["id"] for message in page["messages"]],
        page["next_page_token"],
        page.get(FIELD_PAGE_TOKEN_COUNTS_PLACES, False),
    )


async def _ids(client: MicrosoftOutlookClient, size: int, token: str | None, query: str) -> _Page:
    page = await client.list_message_refs(query, max_results=size, page_token=token)
    return _Page(list(page.ids), page.next_page_token, None)


async def _drafts(
    client: MicrosoftOutlookClient, size: int, token: str | None, query: str
) -> _Page:
    page = await client.list_drafts(query, max_results=size, page_token=token)
    return _Page(
        [draft[FIELD_MAILBOX_DRAFT_ID] for draft in page["messages"]],
        page["next_page_token"],
        page.get(FIELD_PAGE_TOKEN_COUNTS_PLACES, False),
    )


@dataclass(frozen=True, slots=True)
class _Listing:
    """One of the client's listings: how it is read, where, and the date it sorts on."""

    read: Callable[[MicrosoftOutlookClient, int, str | None, str], Awaitable[_Page]]
    endpoint: str
    sorted_on: str

    def mail(self, at: str) -> Mail:
        """A message of this listing's folder, dated ``at``."""
        if self.sorted_on == "lastModifiedDateTime":
            return Mail("Budget", to="paul@example.org", saved=at)
        return Mail("Budget", received=at)


_SEARCH = _Listing(_search, "/me/mailFolders/inbox/messages", "receivedDateTime")
_IDS = _Listing(_ids, "/me/mailFolders/inbox/messages", "receivedDateTime")
_DRAFTS = _Listing(_drafts, "/me/mailFolders/drafts/messages", "lastModifiedDateTime")
every_listing = pytest.mark.parametrize(
    "listing",
    [
        pytest.param(_SEARCH, id="search"),
        pytest.param(_IDS, id="ids"),
        pytest.param(_DRAFTS, id="drafts"),
    ],
)


def _at(second: float) -> str:
    """An instant as Graph writes it, to the second; a finer one when asked."""
    return f"2026-12-08T09:00:{second:04.1f}Z".replace(".0Z", "Z")


@dataclass(slots=True)
class _Mailbox:
    """An open mailbox, and every listing Graph was asked: its endpoint, its parameters."""

    client: MicrosoftOutlookClient
    server: MailServer
    asked: list[tuple[str, dict[str, Any]]]


def _mailbox(
    listing: _Listing, seconds: Sequence[float], monkeypatch: pytest.MonkeyPatch
) -> _Mailbox:
    """A mailbox whose messages arrived at these seconds, the newest first."""
    opened, server = open_mailbox(
        "microsoft", [listing.mail(_at(second)) for second in seconds], monkeypatch
    )
    assert isinstance(opened, MicrosoftOutlookClient)
    mailbox = _Mailbox(opened, server, [])
    ask = opened._make_request

    async def _recorded(
        method: str, endpoint: str, params: dict[str, Any] | None = None, **options: Any
    ) -> dict[str, Any]:
        mailbox.asked.append((endpoint, dict(params or {})))
        return await ask(method, endpoint, params, **options)

    monkeypatch.setattr(opened, "_make_request", _recorded)
    return mailbox


async def _to_the_end(
    listing: _Listing, mailbox: _Mailbox, size: int, query: str = ""
) -> list[_Page]:
    pages: list[_Page] = []
    token: str | None = None
    for _ in range(_NEVER_ENDS):
        pages.append(await listing.read(mailbox.client, size, token, query))
        token = pages[-1].token
        if token is None:
            break
    return pages


@every_listing
class TestADatedListing:
    async def test_the_next_page_is_the_same_request_before_an_instant(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The bound leads the filter, as Graph requires of the date a listing sorts on."""
        mailbox = _mailbox(listing, [5, 4, 3, 2, 1], monkeypatch)
        query = "after:2026/12/01 -has:attachment"

        first = await listing.read(mailbox.client, 2, None, query)
        await listing.read(mailbox.client, 2, first.token, query)

        (endpoint, asked), (then_endpoint, then_asked) = mailbox.asked
        assert endpoint == then_endpoint == listing.endpoint
        assert then_asked == {
            **asked,
            "$filter": f"{listing.sorted_on} lt {_at(4)} and {asked['$filter']}",
        }
        assert len(first.ids) == 2 and not first.by_place

    async def test_a_listing_with_no_condition_is_bounded_too(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [5, 4, 3, 2, 1], monkeypatch)

        first = await listing.read(mailbox.client, 2, None, "")
        await listing.read(mailbox.client, 2, first.token, "")

        assert "$filter" not in mailbox.asked[0][1]
        assert mailbox.asked[1][1]["$filter"] == f"{listing.sorted_on} lt {_at(4)}"

    async def test_messages_of_one_second_stay_together(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A page never ends inside a second: nothing tells which of them it held."""
        mailbox = _mailbox(listing, [9, 8, 5, 5, 5, 2], monkeypatch)

        pages = await _to_the_end(listing, mailbox, 3)

        assert [page.ids for page in pages] == [["m6", "m5"], ["m4", "m3", "m2"], ["m1"]]

    async def test_a_page_never_holds_more_than_asked_and_the_last_names_no_next(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [6, 5, 4, 3, 2, 1], monkeypatch)

        pages = await _to_the_end(listing, mailbox, 2)

        assert [len(page.ids) for page in pages] == [2, 2, 2]
        assert mailbox.server.listings == 3

    async def test_a_page_thinner_than_asked_goes_on_all_the_same(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Graph may answer fewer messages than asked and still name a next page."""
        mailbox = _mailbox(listing, [5, 4, 3, 2, 1], monkeypatch)
        ask = mailbox.client._make_request

        async def _thin(
            method: str, endpoint: str, params: dict[str, Any], **options: Any
        ) -> dict[str, Any]:
            return await ask(method, endpoint, {**params, "$top": 2}, **options)

        monkeypatch.setattr(mailbox.client, "_make_request", _thin)

        pages = await _to_the_end(listing, mailbox, 3)

        assert [message for page in pages for message in page.ids] == ["m5", "m4", "m3", "m2", "m1"]

    async def test_a_date_finer_than_the_second_hides_no_message(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The bound is written to the second: a page that ended between two of them would
        leave what lies there to neither page."""
        mailbox = _mailbox(listing, [9, 6.2, 5.4, 1], monkeypatch)

        pages = await _to_the_end(listing, mailbox, 2)

        assert [page.ids for page in pages] == [["m4", "m3"], ["m2", "m1"]]

    async def test_a_message_without_a_date_among_dated_ones_is_handed(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [], monkeypatch)
        dates = {"m4": _at(9), "m3": None, "m2": _at(5), "m1": _at(4)}
        held = [
            {"id": key, "isDraft": True, **({listing.sorted_on: date} if date else {})}
            for key, date in dates.items()
        ]
        monkeypatch.setattr(
            mailbox.client, "_make_request", AsyncMock(return_value={"value": held})
        )

        page = await listing.read(mailbox.client, 3, None, "")

        assert (page.ids, page.token) == (["m4", "m3", "m2"], f"before={_at(5)}")


@every_listing
class TestWhereNoInstantSaysThePlace:
    async def test_a_second_holding_more_than_a_page_goes_on_by_graph_s_own_link(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [9, 5, 5, 5, 5, 5, 1], monkeypatch)

        pages = await _to_the_end(listing, mailbox, 2)

        assert [message for page in pages for message in page.ids] == [
            "m7",
            "m6",
            "m5",
            "m4",
            "m3",
            "m2",
            "m1",
        ]
        assert all(len(page.ids) <= 2 for page in pages)
        assert [page.by_place for page in pages if page.by_place] == (
            [] if listing is _IDS else [True] * (len(pages) - 2)
        )

    async def test_once_past_that_second_a_date_says_the_place_again(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [9, 5, 5, 5, 5, 5, 4, 3, 2, 1], monkeypatch)

        pages = await _to_the_end(listing, mailbox, 2)

        assert [len(page.ids) for page in pages] == [1, 2, 2, 1, 2, 2]
        tokens = [page.token or "" for page in pages]
        assert [token for token in tokens if token.startswith("before=")] == [
            f"before={_at(6)}",
            f"before={_at(5)}",
            f"before={_at(3)}",
        ]
        if listing is not _IDS:
            assert [page.by_place for page in pages] == [False, True, True, False, False, False]

    async def test_words_are_listed_by_place(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Graph takes a word search with neither a filter nor an order."""
        mailbox = _mailbox(listing, [3, 2, 1], monkeypatch)

        first = await listing.read(mailbox.client, 2, None, "budget")
        last = await listing.read(mailbox.client, 2, first.token, "budget")

        assert first.token is not None and first.token.startswith(MICROSOFT_GRAPH_BASE_URL)
        assert mailbox.asked[0][1]["$top"] == 2
        assert (first.ids, last.ids, last.token) == (["m3", "m2"], ["m1"], None)
        if listing is not _IDS:
            assert (first.by_place, last.by_place) == (True, False)

    async def test_an_empty_page_that_names_a_next_one_is_followed(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """« A page may hold zero results and still name a next »: Microsoft's own words."""
        mailbox = _mailbox(listing, [], monkeypatch)
        following = f"{MICROSOFT_GRAPH_BASE_URL}{listing.endpoint}?$skip=10"
        answer = AsyncMock(return_value={"value": [], "@odata.nextLink": following})
        monkeypatch.setattr(mailbox.client, "_make_request", answer)

        page = await listing.read(mailbox.client, 2, None, "")

        assert (page.ids, page.token) == ([], following)
        assert page.by_place in (True, None)
        answer.assert_awaited_once()

    async def test_a_message_without_a_date_is_never_an_instant(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [], monkeypatch)
        following = f"{MICROSOFT_GRAPH_BASE_URL}{listing.endpoint}?$skip=2"
        undated = [{"id": "m2", "isDraft": True}, {"id": "m1", "isDraft": True}]
        answer = AsyncMock(return_value={"value": undated, "@odata.nextLink": following})
        monkeypatch.setattr(mailbox.client, "_make_request", answer)

        page = await listing.read(mailbox.client, 2, None, "")

        assert (page.ids, page.token) == (["m2", "m1"], following)


@every_listing
class TestATokenThatIsNotOne:
    @pytest.mark.parametrize(
        "token",
        [
            "https://evil.example.com/steal",
            "before=",
            "before=2026-12-08",
            "before=2026-13-45T09:00:00Z",
            "before=2026-12-08T09:00:00Z;",
            "before=2026-12-08T09:00:00Z;a folder",
            "before=2026-12-08T09:00:00Z and isRead eq false",
            "2026-12-08T09:00:00Z",
            "20",
        ],
    )
    async def test_it_is_refused_before_anything_is_asked(
        self, listing: _Listing, token: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mailbox = _mailbox(listing, [3, 2, 1], monkeypatch)

        with pytest.raises(ValueError, match="page_token"):
            await listing.read(mailbox.client, 2, token, "")

        assert mailbox.server.listings == 0

    async def test_an_instant_continues_no_word_search(
        self, listing: _Listing, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The words changed since: page one would be told as the next one."""
        mailbox = _mailbox(listing, [3, 2, 1], monkeypatch)
        dated = await listing.read(mailbox.client, 1, None, "")

        with pytest.raises(ValueError, match="page_token"):
            await listing.read(mailbox.client, 1, dated.token, "budget")


@pytest.mark.parametrize("place", ["in:sent", "in:Clients", "-in:inbox", "in:anywhere"])
async def test_no_place_a_query_names_moves_the_drafts(
    place: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They sit in one folder: naming another, or leaving one out, is no reason to refuse."""
    mailbox = _mailbox(_DRAFTS, [2, 1], monkeypatch)

    page = await _drafts(mailbox.client, 5, None, place)

    assert page.ids == ["m2", "m1"]
    assert [endpoint for endpoint, _asked in mailbox.asked] == [_DRAFTS.endpoint]


class TestAFolderOfThePersonsOwn:
    @pytest.fixture
    def mailbox(self, monkeypatch: pytest.MonkeyPatch) -> _Mailbox:
        opened = _mailbox(_SEARCH, [5, 4, 3, 2, 1], monkeypatch)
        monkeypatch.setattr(opened.client, "_folder_id", AsyncMock(return_value="AAMk/w=="))
        return opened

    async def test_its_id_travels_so_the_folders_are_walked_once(self, mailbox: _Mailbox) -> None:
        """Finding it by name lists every folder, several requests of it (ADR-414)."""
        first = await _search(mailbox.client, 2, None, "in:Clients")
        rest = await _search(mailbox.client, 2, first.token, "in:Clients")

        assert (first.ids, rest.ids) == (["m5", "m4"], ["m3", "m2"])
        assert isinstance(mailbox.client._folder_id, AsyncMock)
        mailbox.client._folder_id.assert_awaited_once_with("Clients")
        assert mailbox.asked[0][0] == mailbox.asked[1][0]

    async def test_an_id_a_model_hands_back_stays_one_segment(self, mailbox: _Mailbox) -> None:
        """The request carries the person's own token: no text of a model reshapes its path."""
        await _search(
            mailbox.client, 2, "before=2026-12-08T09:00:09Z;x/../../messages?y#z", "in:Clients"
        )

        ((endpoint, _asked),) = mailbox.asked
        assert endpoint == "/me/mailFolders/x%2F..%2F..%2Fmessages%3Fy%23z/messages"

    async def test_a_folder_graph_knows_by_name_needs_none(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        opened = _mailbox(_SEARCH, [3, 2, 1], monkeypatch)

        first = await _search(opened.client, 1, None, "in:inbox")

        assert first.token == f"before={_at(3)}"

"""The number of e-mails asked is the number answered, whatever LIA sent meanwhile.

« My last 3 e-mails » answered one (2026-12-25): the chat asked the mailbox for three
messages, set two of LIA's own aside, and handed the one left as the whole answer. Every
reader that filtered AFTER its page had the same hole. The door reads on past what it sets
aside, on the three providers and their three ways of paging (``mail_providers``), under a
bound, and says when it stopped before the number asked.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Final

import pytest

from src.core.config import settings
from src.core.constants import MAIL_PASSED_OVER_MAX, MAIL_SEARCH_PAGES_MAX
from src.core.field_names import (
    FIELD_PAGE_TOKEN_COUNTS_PLACES,
    FIELD_SET_ASIDE_ON_PAGE,
    FIELD_SKIPPED_HITS,
)
from src.domains.connectors.readable_mail import (
    MessageGone,
    ReadableMail,
    latest_readable_mail,
    search_mailbox_drafts,
    search_readable_mail,
    search_shown_mail,
)
from src.domains.shared.sms_command_mail import mint_code
from src.infrastructure.owner_identity import OwnerIdentity
from tests.helpers.lia_own_mail import LIA_MAILBOX
from tests.helpers.mail_providers import (
    BEYOND_ANY_READING,
    ME,
    PROVIDERS,
    Mail,
    open_mailbox,
    subjects,
)

pytestmark = pytest.mark.unit

_LIA = frozenset({LIA_MAILBOX})
_NO_MAILBOX_FOR_LIA: frozenset[str] = frozenset()
#: More pages than any mailbox of these tests holds: a loop past it never ends.
_NEVER_ENDS = 200
#: The largest page a search is asked: what a client allows one request.
_PAGE: Final = settings.api_max_items_per_request
#: A folder, which Graph sorts by date; and words, which it takes with no date and no order.
_A_FOLDER, _WORDS = "in:inbox", "Rome in:inbox"


def _inbox(received: str) -> list[Mail]:
    """One message per letter, newest first: an « L » is LIA's own, any other its subject."""
    return [
        Mail("Re: Rappel", sender=f"LIA <{LIA_MAILBOX}>") if letter == "L" else Mail(letter)
        for letter in received
    ]


def _mails(how_many: int) -> list[Mail]:
    """That many of the person's messages, the newest first, each named by its rank."""
    return [Mail(str(rank)) for rank in range(how_many)]


async def _search(
    client: Any, count: int, page_token: str | None = None, *, query: str = _A_FOLDER
) -> ReadableMail:
    return await search_readable_mail(
        client,
        query,
        count=count,
        lia_addresses=_LIA,
        page_token=page_token,
        use_cache=False,
    )


def _said(found: ReadableMail) -> str:
    return "".join(subjects(found.messages))


def _ranks(*readings: ReadableMail) -> list[int]:
    """The ranks of the messages handed, one reading after the other."""
    return [int(name) for found in readings for name in subjects(found.messages)]


@pytest.mark.parametrize("provider", PROVIDERS)
class TestOnEveryProvider:
    async def test_the_number_asked_is_the_number_answered(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, _server = open_mailbox(provider, _inbox("aLLLLLbcd"), monkeypatch)

        found = await _search(client, 3)

        assert _said(found) == "abc"
        assert found.own_set_aside == 5
        assert not found.stopped_short

    async def test_a_mailbox_lia_never_wrote_to_costs_one_listing(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, server = open_mailbox(provider, _inbox("abcdefgh"), monkeypatch)

        found = await _search(client, 3)

        assert _said(found) == "abc"
        assert server.listings == 1
        # A provider that reads each hit whole is asked for no more than the number asked.
        assert server.reads in (0, 3)

    async def test_continuing_hands_each_message_once_and_counts_each_of_lia_s_once(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        received = "aLLbLcdLLLLLLLLefLgLhiLLLjkL"
        client, _server = open_mailbox(provider, _inbox(received), monkeypatch)
        said: list[str] = []
        set_aside, token = 0, None

        for _ in range(_NEVER_ENDS):
            found = await _search(client, 2, token)
            said.append(_said(found))
            set_aside += found.own_set_aside
            token = found.next_page_token
            if token is None:
                break

        assert "".join(said) == received.replace("L", "")
        assert set_aside == received.count("L")
        # Every page is full until the mailbox has no more to give.
        assert all(len(page) == 2 for page in said if page is not said[-1] and page)

    async def test_lia_s_mail_older_than_the_last_message_answered_is_not_counted(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A listing asked full shows further than the number asked: « 3 left out » would
        tell the person of e-mails that took nobody's place."""
        client, _server = open_mailbox(provider, _inbox("aLbcLLLd"), monkeypatch)

        found = await _search(client, 3)

        assert (_said(found), found.own_set_aside) == ("abc", 1)

    async def test_the_end_of_the_mailbox_is_said_as_such(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, _server = open_mailbox(provider, _inbox("LaLLbL"), monkeypatch)

        found = await _search(client, 10)

        assert _said(found) == "ab"
        assert found.own_set_aside == 4
        assert found.next_page_token is None
        assert not found.stopped_short

    async def test_a_long_run_of_lia_s_mail_is_read_past_in_few_requests(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, server = open_mailbox(provider, _inbox("L" * 30 + "ab"), monkeypatch)

        found = await _search(client, 1)

        assert _said(found) == "a"
        # One message at a time would take thirty-one.
        assert server.listings <= 6

    async def test_the_reading_is_bounded_and_says_it_stopped(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, server = open_mailbox(provider, _inbox("L" * BEYOND_ANY_READING + "a"), monkeypatch)

        found = await _search(client, 3)

        assert found.messages == []
        assert found.stopped_short
        # Each hit is a whole read on Gmail and iCloud: the bound is what they may cost.
        assert server.reads <= MAIL_PASSED_OVER_MAX + 3
        assert server.listings <= MAIL_SEARCH_PAGES_MAX

    async def test_a_reading_that_stopped_can_be_taken_further(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        run = 2 * MAIL_PASSED_OVER_MAX
        client, _server = open_mailbox(provider, _inbox("L" * run + "a"), monkeypatch)
        set_aside, token = 0, None

        for _ in range(_NEVER_ENDS):
            found = await _search(client, 3, token)
            set_aside += found.own_set_aside
            token = found.next_page_token
            if found.messages or token is None:
                break

        assert _said(found) == "a"
        assert set_aside == run

    async def test_lia_s_sms_commands_are_passed_over_on_an_account_without_a_mailbox_for_lia(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        command = Mail(mint_code(), sender=ME, to=ME)
        client, _server = open_mailbox(
            provider, [command, Mail("a"), command, *_inbox("Lb")], monkeypatch
        )

        found = await search_readable_mail(
            client,
            "in:inbox",
            count=3,
            lia_addresses=_NO_MAILBOX_FOR_LIA,
            use_cache=False,
            headers_only=True,
        )

        assert subjects(found.messages) == ["a", "Re: Rappel", "b"]
        assert found.own_set_aside == 2

    async def test_what_the_person_sent_to_lia_and_in_blind_copy_to_somebody_is_theirs(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A listing that left the blind copies out read it as a note to LIA alone."""
        client, _server = open_mailbox(
            provider,
            [
                Mail("note to LIA", sender=ME, to=LIA_MAILBOX, sent=True),
                Mail("shared", sender=ME, to=LIA_MAILBOX, bcc="paul@example.org", sent=True),
                Mail("to Paul", sender=ME, to="paul@example.org", sent=True),
            ],
            monkeypatch,
        )

        found = await search_readable_mail(
            client,
            "in:sent",
            count=2,
            lia_addresses=_LIA,
            use_cache=False,
            headers_only=True,
        )

        assert subjects(found.messages) == ["shared", "to Paul"]
        assert found.own_set_aside == 1


@pytest.mark.parametrize("provider", PROVIDERS)
class TestContinuingOnceTheMailboxMoved:
    """« Archive these, then the next three »: the mailbox moves between two readings.

    A mark saying HOW MANY messages of its page are done with slides with it: three archived
    meanwhile, and the next three were skipped, never shown and never said.
    """

    @pytest.mark.parametrize("archived", ["b", "c", "bc"])
    async def test_what_was_archived_meanwhile_hides_nothing(
        self, provider: str, archived: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, server = open_mailbox(provider, _inbox("aLLbcdefgh"), monkeypatch)
        first = await _search(client, 3)
        assert _said(first) == "abc"
        server.archive(*archived)

        following = await _search(client, 3, first.next_page_token)

        assert _said(following) == "def"
        # LIA's own were counted by the first reading: they are not left out twice.
        assert following.own_set_aside == 0

    async def test_what_arrived_meanwhile_tells_nothing_twice(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, server = open_mailbox(provider, _inbox("aLLbcdefgh"), monkeypatch)
        first = await _search(client, 3)
        server.receive(Mail("X"))
        server.receive(Mail("Y"))

        told, token = _said(first), first.next_page_token
        for _ in range(_NEVER_ENDS):
            if token is None:
                break
            # One at a time: the mark is written again before the messages it named are met.
            found = await _search(client, 1, token)
            told, token = told + _said(found), found.next_page_token

        assert "".join(sorted(told.replace("X", "").replace("Y", ""))) == "abcdefgh"
        assert len(set(told)) == len(told)


@pytest.mark.parametrize("query", [_A_FOLDER, _WORDS], ids=["a folder", "words"])
@pytest.mark.parametrize("provider", PROVIDERS)
class TestWhatWasHandedLeavesTheList:
    """« Archive these, then the next ones »: what was just handed is the first to leave.

    A page read to its end handed the provider's own token. Gmail's names the message where it
    stopped; Graph's and the iCloud client's counted places, so a page archived whole hid as
    many messages from the next reading, without a word.
    """

    async def test_a_page_archived_whole_hides_none_of_the_next(
        self, provider: str, query: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, server = open_mailbox(provider, _mails(3 * _PAGE), monkeypatch)
        first = await _search(client, _PAGE, query=query)
        server.archive(*subjects(first.messages))

        following = await _search(client, _PAGE, first.next_page_token, query=query)

        assert _ranks(first, following) == list(range(2 * _PAGE))

    async def test_two_pages_archived_together_hide_nothing(
        self, provider: str, query: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """« Show me more », then « archive all that »: fifty messages leave at once."""
        client, server = open_mailbox(provider, _mails(3 * _PAGE), monkeypatch)
        first = await _search(client, _PAGE, query=query)
        second = await _search(client, _PAGE, first.next_page_token, query=query)
        server.archive(*subjects(first.messages), *subjects(second.messages))

        third = await _search(client, _PAGE, second.next_page_token, query=query)

        assert _ranks(first, second, third) == list(range(3 * _PAGE))

    async def test_the_last_ones_shown_archived_alone_hide_nothing(
        self, provider: str, query: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ten, ten and ten: the third reading ends inside the second page, past messages of
        the first. Those it handed leave both pages."""
        client, server = open_mailbox(provider, _mails(3 * _PAGE), monkeypatch)
        read = [await _search(client, 10, query=query)]
        for _ in range(2):
            read.append(await _search(client, 10, read[-1].next_page_token, query=query))
        server.archive(*subjects(read[-1].messages))

        read.append(await _search(client, 10, read[-1].next_page_token, query=query))

        assert _ranks(*read) == list(range(40))

    @pytest.mark.parametrize("asked", [3, 10, _PAGE])
    async def test_a_mailbox_emptied_as_it_is_read_is_handed_whole_and_once(
        self, provider: str, query: str, asked: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        held = 2 * _PAGE + 7
        client, server = open_mailbox(provider, _mails(held), monkeypatch)
        handed: list[int] = []
        token = None

        for _ in range(_NEVER_ENDS):
            found = await _search(client, asked, token, query=query)
            handed += _ranks(found)
            server.archive(*subjects(found.messages))
            token = found.next_page_token
            if token is None:
                break

        assert handed == list(range(held))

    async def test_what_arrives_deep_in_a_listing_tells_nothing_twice(
        self, provider: str, query: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        held = 3 * _PAGE
        client, server = open_mailbox(provider, _mails(held), monkeypatch)
        first = await _search(client, _PAGE, query=query)
        second = await _search(client, _PAGE, first.next_page_token, query=query)
        for _ in range(5):
            server.receive(Mail("-1"))

        handed, token = _ranks(first, second), second.next_page_token
        for _ in range(_NEVER_ENDS):
            if token is None:
                break
            found = await _search(client, _PAGE, token, query=query)
            handed, token = handed + _ranks(found), found.next_page_token

        assert sorted(rank for rank in handed if rank >= 0) == list(range(held))


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_page_read_to_its_end_costs_one_listing_to_go_on_from(
    provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Going on from the last message is the same request, one bound more (ADR-414)."""
    client, server = open_mailbox(provider, _mails(3 * _PAGE), monkeypatch)
    first = await _search(client, _PAGE)

    await _search(client, _PAGE, first.next_page_token)

    assert server.listings == 2


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_page_stopped_inside_costs_one_listing_to_go_on_from(
    provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is asked for what was done with on it and what is missing, together: asked for
    the missing alone, it would give back what was handed and call for another."""
    client, server = open_mailbox(provider, _inbox("aLLbcdefgh"), monkeypatch)
    first = await _search(client, 3)
    before = server.listings

    following = await _search(client, 3, first.next_page_token)

    assert (_said(first), _said(following)) == ("abc", "def")
    assert server.listings - before == 1


@pytest.mark.parametrize("shown", [False, True], ids=["the chat", "the mail screen"])
async def test_words_on_microsoft_cost_the_pages_read_again_and_no_more(
    shown: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each is one request of heads, whatever the page holds: two of them at most."""
    client, server = open_mailbox("microsoft", _mails(6 * _PAGE), monkeypatch)
    token, costs = None, []

    for _ in range(4):
        before = server.listings
        found = (
            await search_shown_mail(
                client, _WORDS, count=_PAGE, page_token=token, use_cache=False, headers_only=True
            )
            if shown
            else await _search(client, _PAGE, token, query=_WORDS)
        )
        token = found.next_page_token
        costs.append(server.listings - before)

    assert costs == [1, 2, 3, 3]


def _at(minute: int) -> str:
    return (datetime(2026, 12, 9, tzinfo=UTC) - timedelta(minutes=minute)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


@pytest.mark.parametrize("sharing", [2, 7, 2 * _PAGE + 3])
@pytest.mark.parametrize("ahead", [0, _PAGE - 1])
async def test_messages_of_one_second_are_each_handed_once(
    ahead: int, sharing: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Outlook dates a message to the second: a mailing, or a mailbox moved from another
    provider, fills one second with more messages than a page holds."""
    held = ahead + sharing + _PAGE
    minutes = [*range(ahead), *[ahead] * sharing, *range(ahead + 1, ahead + 1 + _PAGE)]
    mails = [Mail(str(rank), received=_at(minute)) for rank, minute in enumerate(minutes)]
    client, server = open_mailbox("microsoft", mails, monkeypatch)
    handed: list[int] = []
    token = None

    for _ in range(_NEVER_ENDS):
        found = await _search(client, 10, token)
        handed += _ranks(found)
        # Every other one is archived: some of the second's messages leave, some stay.
        server.archive(*subjects(found.messages)[::2])
        token = found.next_page_token
        if token is None:
            break

    assert handed == list(range(held))


@pytest.mark.parametrize("query", ["", "to:paul"], ids=["every draft", "to somebody"])
@pytest.mark.parametrize("provider", ["microsoft", "apple"])
async def test_drafts_trashed_as_they_are_listed_hide_none_of_the_others(
    provider: str, query: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = 2 * _PAGE + 7
    drafts = [Mail(str(rank), to="paul@example.org", saved=_at(rank)) for rank in range(held)]
    client, server = open_mailbox(provider, drafts, monkeypatch)
    handed: list[int] = []
    token = None

    for _ in range(_NEVER_ENDS):
        found = await search_mailbox_drafts(
            client, query, count=10, page_token=token, headers_only=True
        )
        handed += _ranks(found)
        server.archive(*subjects(found.messages))
        token = found.next_page_token
        if token is None:
            break

    assert handed == list(range(held))


@pytest.mark.parametrize("headers_only", [True, False])
async def test_a_search_of_drafts_that_stopped_can_be_taken_further(
    headers_only: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Graph checks the date on each page, and a page read again was checked already: counted
    twice, it would spend the reading before anything new was read, for ever."""
    recent = [Mail("recent", to="paul@example.org", saved=_at(rank)) for rank in range(12 * _PAGE)]
    old = Mail("old", to="paul@example.org", saved="2026-09-12T08:00:00Z")
    client, _server = open_mailbox("microsoft", [*recent, old], monkeypatch)
    token = None

    for _ in range(_NEVER_ENDS):
        found = await search_mailbox_drafts(
            client,
            "to:paul before:2026/10/01",
            count=_PAGE,
            page_token=token,
            headers_only=headers_only,
        )
        token = found.next_page_token
        if found.messages or token is None:
            break

    assert subjects(found.messages) == ["old"]


@pytest.mark.parametrize("filed_away", [True, False], ids=["filed away", "left there"])
@pytest.mark.parametrize("query", [_A_FOLDER, _WORDS], ids=["a folder", "words"])
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_the_person_s_own_view_turns_full_pages_and_leaves_nothing_out(
    provider: str, query: str, filed_away: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Tools show the mailbox as it is, LIA's e-mails with the others; what had to be
    read again to reach a page is no page the person turned."""
    held = 3 * _PAGE + 4
    lia = f"LIA <{LIA_MAILBOX}>"
    mails = [Mail(str(rank), sender=lia) if rank % 3 else Mail(str(rank)) for rank in range(held)]
    client, server = open_mailbox(provider, mails, monkeypatch)
    pages: list[list[int]] = []
    token = None

    for _ in range(_NEVER_ENDS):
        found = await search_shown_mail(
            client, query, count=_PAGE, page_token=token, use_cache=False, headers_only=True
        )
        pages.append(_ranks(found))
        if filed_away:
            server.archive(*subjects(found.messages))
        token = found.next_page_token
        if token is None:
            break

    assert [len(page) for page in pages] == [_PAGE, _PAGE, _PAGE, 4]
    assert [rank for page in pages for rank in page] == list(range(held))


async def test_a_mark_never_carries_a_token_past_the_provider_s_own_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The request carries the person's bearer token, and a model hands the token back."""
    client, server = open_mailbox("microsoft", _inbox("aLb"), monkeypatch)
    first = await _search(client, 1)
    assert first.next_page_token is not None

    with pytest.raises(ValueError, match="page_token"):
        await _search(client, 1, first.next_page_token + "https://evil.example.com/steal")

    assert server.listings == 1


async def test_a_correspondent_s_older_mail_is_found_under_all_they_wrote_since(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """« Paul's e-mails from before October »: Graph's search takes no date beside a name, so
    each page is checked once listed. It is one request whatever it holds: what is passed
    over there costs nothing, and the messages asked for are the ones under it."""
    since = [Mail("since")] * (3 * MAIL_PASSED_OVER_MAX)
    before = [Mail(letter, received="2026-09-20T09:00:00Z") for letter in "abcd"]
    client, server = open_mailbox("microsoft", [*since, *before], monkeypatch)

    found = await search_readable_mail(
        client, "from:Paul before:2026/10/01", count=3, lia_addresses=_LIA, use_cache=False
    )

    assert _said(found) == "abc"
    assert not found.stopped_short
    assert server.listings <= MAIL_SEARCH_PAGES_MAX


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(
    "damaged",
    [
        "done=12;",
        "done=0123456",
        "done=0123456z;",
        "done=01234567,0123456;",
        "done=01234567,01234567,01234567;",
    ],
)
async def test_a_damaged_mark_is_refused_before_anything_is_asked(
    provider: str, damaged: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model copies the token back. IMAP reads one it does not know as page one: the same
    messages again, told as the next ones."""
    client, server = open_mailbox(provider, _inbox("aLLbcdefgh"), monkeypatch)

    with pytest.raises(ValueError, match="page_token"):
        await _search(client, 3, damaged)

    assert server.listings == 0


#: The person whose mailbox the tests read: their one address is the recipient of the mail.
_OWNER: Final = OwnerIdentity.build(
    full_name="Jeanne Fictional",
    login_email=ME,
    account_addresses=(),
    phone_number=None,
    phone_verified=False,
)
#: A search that names no folder: what the chat asks for the person's received mail.
_RECEIVED_SEARCH: Final = "-in:draft -in:trash"


def _note_and_reply(provider: str) -> list[Mail]:
    """A note the person sent themselves, then a reply they sent to Paul alone, then a, b, c.

    Gmail keeps the note ONCE, labelled ``SENT`` (and ``INBOX``), and its search covers what
    the person sent; Outlook and iCloud file a copy of the note in the inbox, and keep what
    was sent to others in the Sent folder, which a search naming no folder never reads.
    """
    return [
        Mail("note", sender=f"Jeanne <{ME}>", to=ME, sent=provider == "google"),
        Mail("reply", sender=f"Jeanne <{ME}>", to="Paul <paul@example.org>", sent=True),
        Mail("a"),
        Mail("b"),
        Mail("c"),
    ]


@pytest.mark.parametrize("provider", PROVIDERS)
class TestTheReceivedSide:
    async def test_a_note_to_oneself_is_received_and_mail_sent_to_others_is_not(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """« My 3 latest received e-mails »: the note the person sent themselves is one of
        them (owner's rule, 2026-12-26), what they sent to Paul alone is not, and the door
        reads on past it to the number asked."""
        client, _server = open_mailbox(provider, _note_and_reply(provider), monkeypatch)

        found = await search_readable_mail(
            client,
            _RECEIVED_SEARCH,
            count=3,
            lia_addresses=_LIA,
            use_cache=False,
            received_by=_OWNER,
        )

        assert subjects(found.messages) == ["note", "a", "b"]
        assert found.unreceived_set_aside == (1 if provider == "google" else 0)
        assert found.own_set_aside == 0
        assert not found.stopped_short

    async def test_without_a_side_nothing_of_the_persons_is_set_aside(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, _server = open_mailbox(provider, _note_and_reply(provider), monkeypatch)

        found = await search_readable_mail(
            client, _RECEIVED_SEARCH, count=3, lia_addresses=_LIA, use_cache=False
        )

        expected = ["note", "reply", "a"] if provider == "google" else ["note", "a", "b"]
        assert subjects(found.messages) == expected
        assert found.unreceived_set_aside == 0

    async def test_an_identity_that_names_no_address_sets_nothing_of_the_persons_aside(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without the person's addresses a note to oneself cannot be told from mail sent to
        others: a note is never hidden on a guess (owner's rule), so nothing is set aside."""
        client, _server = open_mailbox(provider, _note_and_reply(provider), monkeypatch)

        found = await search_readable_mail(
            client,
            _RECEIVED_SEARCH,
            count=3,
            lia_addresses=_LIA,
            use_cache=False,
            received_by=OwnerIdentity.empty(),
        )

        assert "note" in subjects(found.messages)
        assert found.unreceived_set_aside == 0


class _Scripted:
    """A mailbox answering scripted pages, by their token."""

    SEARCH_HITS_ARE_WHOLE = True

    def __init__(self, pages: dict[str | None, dict[str, Any]]) -> None:
        self.pages = pages
        self.tokens: list[str | None] = []

    async def search_emails(
        self,
        query: str,
        max_results: int = 10,
        fields: list[str] | None = None,
        use_cache: bool = True,
        page_token: str | None = None,
        headers_only: bool = False,
    ) -> dict[str, Any]:
        self.tokens.append(page_token)
        return self.pages[page_token]


def _hit(subject: str) -> dict[str, Any]:
    return {"id": subject, "subject": subject, "from": "paul@example.org", "to": ME}


#: One of LIA's own e-mails, as a page lists it.
_LIA_S = [{"id": "own", "subject": "Re: Rappel", "from": f"LIA <{LIA_MAILBOX}>", "to": ME}]


class TestAPageThatIsNotWhole:
    async def test_what_the_provider_checked_out_of_its_page_is_made_up_for(self) -> None:
        """Graph checks on the page what its search cannot carry: the page comes back thin."""
        client = _Scripted(
            {
                None: {
                    "messages": [_hit("a")],
                    FIELD_SET_ASIDE_ON_PAGE: 2,
                    "next_page_token": "2",
                },
                "2": {"messages": [_hit("b"), _hit("c")], "next_page_token": None},
            }
        )

        found = await _search(client, 3)

        assert _said(found) == "abc"
        # None of LIA's: a message that does not match the search is nothing left out.
        assert found.own_set_aside == 0

    async def test_a_page_checked_empty_is_read_past(self) -> None:
        client = _Scripted(
            {
                None: {"messages": [], FIELD_SET_ASIDE_ON_PAGE: 3, "next_page_token": "2"},
                "2": {"messages": [_hit("a")], "next_page_token": None},
            }
        )

        assert _said(await _search(client, 1)) == "a"

    async def test_a_message_that_could_not_be_read_keeps_its_place_and_is_counted(self) -> None:
        """It is one of the messages asked: the reader says it, nothing older stands for it."""
        client = _Scripted(
            {
                None: {
                    "messages": [_hit("a"), *_LIA_S],
                    FIELD_SKIPPED_HITS: 1,
                    "next_page_token": "2",
                },
                "2": {"messages": [_hit("b"), _hit("c")], "next_page_token": None},
            }
        )

        found = await _search(client, 3)

        assert (_said(found), found.skipped_hits) == ("ab", 1)
        assert not found.stopped_short

    async def test_a_mailbox_that_refuses_every_read_is_asked_for_no_more(self) -> None:
        """A rate-limited mailbox answers its list and none of its messages: reading on would
        ask it ten times what it just refused."""
        refused = {"messages": [], FIELD_SKIPPED_HITS: 3, "next_page_token": "2"}
        client = _Scripted({None: refused, "2": refused})

        found = await _search(client, 3)

        assert (found.messages, found.skipped_hits) == ([], 3)
        assert client.tokens == [None]

    async def test_on_a_page_read_again_it_takes_nobody_s_place_a_second_time(self) -> None:
        """It is said again, since nothing tells it from a new failure; the number asked is
        answered all the same."""
        client = _Scripted(
            {
                None: {"messages": _LIA_S * 2, "next_page_token": "2"},
                "2": {
                    "messages": [_hit("a"), _hit("b"), _hit("c"), _hit("d")],
                    FIELD_SKIPPED_HITS: 1,
                    "next_page_token": "3",
                },
                "3": {"messages": [_hit("e")], "next_page_token": None},
            }
        )
        first = await _search(client, 3)

        following = await _search(client, 3, first.next_page_token)

        assert (_said(first), first.skipped_hits) == ("ab", 1)
        assert (_said(following), following.skipped_hits) == ("cde", 1)

    async def test_a_page_read_again_that_is_refused_whole_costs_one_page_more_at_most(
        self,
    ) -> None:
        client = _Scripted(
            {
                None: {"messages": [_hit("a"), _hit("b")], "next_page_token": "2"},
                "2": {"messages": [], FIELD_SKIPPED_HITS: 2, "next_page_token": "3"},
                "3": {"messages": [], FIELD_SKIPPED_HITS: 2, "next_page_token": "4"},
            }
        )
        first = await _search(client, 1)
        client.pages[None] = {"messages": [], FIELD_SKIPPED_HITS: 2, "next_page_token": "2"}
        client.tokens.clear()

        following = await _search(client, 1, first.next_page_token)

        assert (following.messages, following.skipped_hits) == ([], 4)
        assert client.tokens == [None, "2"]

    async def test_an_empty_page_is_not_the_end_of_the_mailbox(self) -> None:
        """Microsoft Graph documents it: only a page that names no next one is the last."""
        client = _Scripted(
            {
                None: {"messages": [_hit("a")], "next_page_token": "2"},
                "2": {"messages": [], "next_page_token": "3"},
                "3": {"messages": [_hit("b")], "next_page_token": None},
            }
        )

        found = await _search(client, 3)

        assert (_said(found), found.stopped_short) == ("ab", False)

    async def test_a_provider_that_repeats_its_page_is_not_read_for_ever(self) -> None:
        client = _Scripted(
            {
                None: {"messages": [_hit("a")], "next_page_token": "2"},
                "2": {"messages": [_hit("b")], "next_page_token": "2"},
            }
        )

        found = await _search(client, 5)

        assert (_said(found), found.stopped_short) == ("ab", True)
        assert len(client.tokens) == MAIL_SEARCH_PAGES_MAX

    async def test_a_message_two_pages_list_is_handed_once(self) -> None:
        """Mail that arrives between two pages pushes the last message onto the next one."""
        client = _Scripted(
            {
                None: {"messages": [_hit("a"), _hit("b")], "next_page_token": "2"},
                "2": {"messages": [_hit("b"), _hit("c")], "next_page_token": None},
            }
        )

        assert _said(await _search(client, 4)) == "abc"

    async def test_a_hit_without_an_id_is_no_message(self) -> None:
        client = _Scripted({None: {"messages": [{"subject": "?"}, _hit("a")]}})

        assert _said(await _search(client, 2)) == "a"


class TestATokenThatCountsPlaces:
    """A word search on Microsoft Graph: its next page starts at a PLACE of the results."""

    @staticmethod
    def _by_place(*names: str, following: str | None) -> dict[str, Any]:
        return {
            "messages": [_hit(name) for name in names],
            "next_page_token": following,
            FIELD_PAGE_TOKEN_COUNTS_PLACES: following is not None,
        }

    async def test_within_a_reading_it_is_followed_at_once(self) -> None:
        """Nothing moves between two pages of one breath: no page is read twice there."""
        client = _Scripted(
            {
                None: self._by_place("a", "b", following="2"),
                "2": self._by_place("c", "d", following="3"),
                "3": self._by_place("e", following=None),
            }
        )

        assert _said(await _search(client, 5)) == "abcde"
        assert client.tokens == [None, "2", "3"]

    async def test_it_is_never_handed_to_a_later_reading_by_itself(self) -> None:
        client = _Scripted(
            {
                None: self._by_place("a", "b", following="2"),
                "2": self._by_place("c", "d", following="3"),
                "3": self._by_place("e", following=None),
            }
        )
        first = await _search(client, 2)
        client.tokens.clear()

        following = await _search(client, 2, first.next_page_token)

        assert first.next_page_token != "2"
        assert (_said(following), client.tokens) == ("cd", [None, "2"])

    async def test_a_reading_deep_in_the_results_goes_back_two_pages_at_most(self) -> None:
        pages: dict[str | None, dict[str, Any]] = {
            None: self._by_place("a", "b", following="2"),
            "2": self._by_place("c", "d", following="3"),
            "3": self._by_place("e", "f", following="4"),
            "4": self._by_place("g", "h", following="5"),
            "5": self._by_place("i", following=None),
        }
        client = _Scripted(pages)
        token, asked = None, []

        for _ in range(4):
            found = await _search(client, 2, token)
            token = found.next_page_token
            asked.append(list(client.tokens))
            client.tokens.clear()

        assert asked == [[None], [None, "2"], [None, "2", "3"], ["2", "3", "4"]]

    async def test_the_end_of_the_results_is_the_end(self) -> None:
        client = _Scripted({None: self._by_place("a", "b", following=None)})

        found = await _search(client, 2)

        assert (_said(found), found.next_page_token) == ("ab", None)


class TestWhatThePageSaysOfItself:
    async def test_the_estimate_is_the_first_page_s_and_the_cache_any_page_s(self) -> None:
        client = _Scripted(
            {
                None: {
                    "messages": [_hit("a")],
                    "resultSizeEstimate": 137,
                    "next_page_token": "2",
                    "from_cache": False,
                },
                "2": {
                    "messages": [_hit("b")],
                    "resultSizeEstimate": 12,
                    "next_page_token": None,
                    "from_cache": True,
                },
            }
        )

        found = await _search(client, 2)

        assert (found.size_estimate, found.from_cache) == (137, True)

    async def test_a_page_read_whole_hands_the_provider_s_own_token(self) -> None:
        client = _Scripted({None: {"messages": [_hit("a"), _hit("b")], "next_page_token": "tok"}})

        assert (await _search(client, 2)).next_page_token == "tok"

    async def test_the_number_asked_and_found_is_never_a_reading_that_stopped(self) -> None:
        client = _Scripted({None: {"messages": [_hit("a")], "next_page_token": "tok"}})

        assert not (await _search(client, 1)).stopped_short


class TestReadingFromIds:
    """A delta names ids, newest first: LIA's own take no place among those read."""

    @staticmethod
    def _reader(received: str) -> tuple[list[str], Any, list[str]]:
        mails = {
            f"m{rank}": {
                "id": f"m{rank}",
                "subject": mail.subject,
                "from": mail.sender,
                "to": mail.to,
            }
            for rank, mail in enumerate(_inbox(received))
        }
        read: list[str] = []

        async def reader(message_id: str) -> dict[str, Any] | None:
            read.append(message_id)
            message = mails[message_id]
            return None if message["subject"] == "?" else message

        return list(mails), reader, read

    async def test_the_latest_readable_messages_are_found_past_lia_s(self) -> None:
        ids, reader, read = self._reader("LLLLLabcd")

        messages = await latest_readable_mail(ids, reader, count=2, lia_addresses=_LIA)

        assert "".join(subjects(messages)) == "ab"
        # Nothing is read past the number asked.
        assert read == ids[:7]

    async def test_a_message_nobody_could_read_keeps_its_place(self) -> None:
        """A mailbox that refuses its reads is asked for no more than the number wanted."""
        ids, reader, read = self._reader("a???????")

        messages = await latest_readable_mail(ids, reader, count=3, lia_addresses=_LIA)

        assert "".join(subjects(messages)) == "a"
        assert read == ids[:3]

    async def test_a_message_deleted_since_it_was_named_takes_no_place(self) -> None:
        """Gone is an answer: nothing is left to read there, and the next one is read."""
        ids, reader, read = self._reader("LLabc")
        gone = {"m0", "m2"}

        async def past_the_gone(message_id: str) -> dict[str, Any] | None:
            message: dict[str, Any] | None = await reader(message_id)
            if message_id in gone:
                raise MessageGone
            return message

        messages = await latest_readable_mail(ids, past_the_gone, count=2, lia_addresses=_LIA)

        assert "".join(subjects(messages)) == "bc"
        assert read == ids

    async def test_a_message_the_reader_does_not_count_is_handed_and_takes_no_place(
        self,
    ) -> None:
        """A reader that needs a message without counting it says so (the mail put away)."""
        ids, reader, read = self._reader("xaxLxbc")

        messages = await latest_readable_mail(
            ids,
            reader,
            count=2,
            lia_addresses=_LIA,
            takes_a_place=lambda message: message["subject"] != "x",
        )

        assert "".join(subjects(messages)) == "xaxxb"
        assert read == ids[:6]

    async def test_the_reading_of_messages_that_take_no_place_is_bounded(self) -> None:
        ids, reader, read = self._reader("x" * (3 * MAIL_PASSED_OVER_MAX))

        await latest_readable_mail(
            ids, reader, count=2, lia_addresses=_LIA, takes_a_place=lambda _: False
        )

        assert len(read) <= MAIL_PASSED_OVER_MAX + 2

    async def test_the_reading_of_messages_all_gone_is_bounded(self) -> None:
        asked: list[str] = []

        async def gone(message_id: str) -> dict[str, Any] | None:
            asked.append(message_id)
            raise MessageGone

        named = [f"m{rank}" for rank in range(3 * MAIL_PASSED_OVER_MAX)]

        assert await latest_readable_mail(named, gone, count=2, lia_addresses=_LIA) == []
        assert len(asked) <= MAIL_PASSED_OVER_MAX + 2

    async def test_the_reading_is_bounded(self) -> None:
        ids, reader, read = self._reader("L" * (3 * MAIL_PASSED_OVER_MAX))

        assert await latest_readable_mail(ids, reader, count=2, lia_addresses=_LIA) == []
        assert len(read) <= MAIL_PASSED_OVER_MAX + 2

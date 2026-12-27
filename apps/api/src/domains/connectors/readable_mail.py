"""The person's e-mails a reader asks for, in the number it asks for (ADR-427 amendment).

What LIA exchanged with the person by e-mail lands in the mailbox it reads for them, and is
set aside wherever a model reads it (``shared/lia_own_mail``). Set aside AFTER the page was
listed, it took the place of the person's own mail: « my last 3 e-mails » answered one, and
the answer said there was no other (2026-12-25). A provider's own page comes back thin the
same way, when Graph checks on it what its search cannot carry.

So a reader never filters a page of its own. It asks this door for ``count`` messages, and
the door reads on past what it sets aside:

- :func:`search_readable_mail` — a search, page after page;
- :func:`search_mailbox_drafts` — the person's own drafts, the same way: LIA has none
  there, but a page Graph checked comes back as thin;
- :func:`search_shown_mail` — one page of the mailbox as it is, for the person's own view;
- :func:`latest_readable_mail` — a list of messages somebody else named (a Gmail delta).

Nothing here names a provider. The rule that decides is ``is_lia_traffic``, read on each
message: an exclusion written in the query would be wider than it (a provider matches a
piece of an address), and would hide the person's own mail (ADR-276).

A search for the person's RECEIVED mail alone says whose (``received_by``), and what that
person wrote without receiving it (sent to others alone, a draft) is passed over the same
way, by the one authorship predicate (``core/mail_authorship``). Never by ``-in:sent``:
Gmail keeps a note the person sent themselves ONCE, labelled ``SENT`` and ``INBOX``, and the
operator dropped it — a message the owner sends themself is one they want seen, never one
set aside (owner's rule, 2026-12-26). What a listing costs
is read from the client's contract: where a hit is a whole read (``SEARCH_HITS_ARE_WHOLE``),
the first page is the number asked, so a mailbox LIA never wrote to costs what it always
did; where a listing is one request whatever its size, it is asked full.

The end of a search is a page that names no next one: an empty page is not (Microsoft Graph
documents it). So the reading is bounded: in pages everywhere (``MAIL_SEARCH_PAGES_MAX``),
and in messages passed over where each is a whole read (``MAIL_PASSED_OVER_MAX``). It says
when it stopped before the number asked (``stopped_short``): more may match, and « no other
mail » would be a claim nobody checked.

The mailbox moves between two readings, and what was just handed is the first to leave it
(« archive these, then the next ones »). So a place is never counted across two of them:

- a page read to its end hands the provider's own token, which says where that page ended;
- where the reading stopped inside a page, its token is a mark: the messages of the page
  done with, by name, then the token of that page, which is read again;
- a word search on Microsoft Graph is continued by a count of places alone, and its pages
  say so (``FIELD_PAGE_TOKEN_COUNTS_PLACES``). Within a reading that token is followed at
  once. It is never handed to a later one: a mark is, naming the last page read, and the
  page before it when a count of places led to the last. Those pages are read again first,
  and what moved up into them is found there.

A mark carries the provider's token untouched, so the client still checks it as it checks its
own.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Final

from src.core.config import settings
from src.core.constants import MAIL_PASSED_OVER_MAX, MAIL_SEARCH_PAGES_MAX
from src.core.field_names import (
    FIELD_MAILBOX_DRAFT_ID,
    FIELD_PAGE_TOKEN_COUNTS_PLACES,
    FIELD_SET_ASIDE_ON_PAGE,
    FIELD_SKIPPED_HITS,
)
from src.core.mail_authorship import mail_authorship, owner_received
from src.domains.connectors.clients.mail_folders import PAGE_TOKEN_REFUSED
from src.domains.connectors.clients.protocols import EmailClientProtocol
from src.domains.shared.lia_own_mail import is_lia_traffic
from src.infrastructure.owner_identity import OwnerIdentity

__all__ = [
    "COMMANDS_ALONE",
    "MessageGone",
    "ReadableMail",
    "latest_readable_mail",
    "search_mailbox_drafts",
    "search_readable_mail",
    "search_shown_mail",
]

#: What a reader that shows the person what LIA wrote to them hands as LIA's addresses: its
#: SMS command e-mails alone are then left out (``mail_listers.OwnMail.SHOWN``).
COMMANDS_ALONE: Final[frozenset[str]] = frozenset()

#: A message's short name in a mark: enough to know it again on its page, where a wrong match
#: would hide a message (one chance in millions on a full page).
_SHORT_NAME_LENGTH: Final = 8
#: Where a reading goes on by reading a page again, or two: the short names of each one's
#: messages done with, then the token of the first of them (none for the first page of the
#: search). No provider writes a token that opens so.
_MARK: Final = "done="
_NAMES: Final = rf"((?:[0-9a-f]{{{_SHORT_NAME_LENGTH}}})*)"
_PAGES_READ_AGAIN: Final = re.compile(rf"{_MARK}{_NAMES}(?:,{_NAMES})?;(.*)", re.DOTALL)

#: One page of a listing: how many messages it is asked, and its token.
_ListPage = Callable[[int, str | None], Awaitable[Mapping[str, Any]]]


@dataclass(frozen=True, slots=True)
class ReadableMail:
    """What a search found for a reader, once LIA's own traffic was left out.

    Attributes:
        messages: The messages, in the mailbox's order: never more than the number asked.
        own_set_aside: How many of LIA's own were passed over to find them, those older than
            the last one handed left to the next reading: each is counted once.
        unreceived_set_aside: How many the person wrote without receiving them (sent to
            others alone, a draft) were passed over, counted the same way; zero for a
            reading that asks for every side.
        skipped_hits: How many hits the provider listed and could not read. Each keeps its
            place among those asked, once: a mailbox that refuses its reads is asked for no
            more.
        next_page_token: Continues the search after the last message handed; None at its end.
        size_estimate: The provider's estimate of the matches, when it states one.
        from_cache: Whether a page came from the client's cache.
        stopped_short: Whether the reading stopped before the number asked while more may
            match: never to be told as « no other mail ».
    """

    messages: list[dict[str, Any]]
    own_set_aside: int
    unreceived_set_aside: int
    skipped_hits: int
    next_page_token: str | None
    size_estimate: int | None
    from_cache: bool
    stopped_short: bool


@dataclass(frozen=True, slots=True)
class _PageRead:
    """A page of the reading, as a mark would name it.

    Attributes:
        token: What reached it; None for the first page of the search.
        by_place: Whether that token counted places.
        done: The short names of its messages done with.
        whole: Whether they are all it holds.
    """

    token: str | None
    by_place: bool
    done: list[str]
    whole: bool


@dataclass(slots=True)
class _Reading:
    """One search under way: what it holds, what it passed over, where it goes next."""

    count: int
    #: Whether each message listed is a whole read, or a page one request whatever it holds.
    hits_are_whole: bool
    leaves_out: Callable[[Mapping[str, Any]], bool]
    #: What the reading does not ask for: the person's mail they never received, for a
    #: search of their received side alone.
    unasked: Callable[[Mapping[str, Any]], bool]
    #: How many pages it may read, those an earlier reading was through left out.
    pages_max: int
    #: The page to read next.
    token: str | None
    #: The messages done with, by their short names: those the mark named, then each one met.
    done: set[str]
    #: The pages to read again, each by how many messages done with it is expected to hold.
    again: tuple[int, ...]
    #: Whether the token of the page to read next counts places.
    by_place: bool = False
    pages: list[_PageRead] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)
    own_set_aside: int = 0
    unreceived_set_aside: int = 0
    skipped_hits: int = 0
    #: How many of those stand for a message asked: the ones of a page never read before.
    unread: int = 0
    #: What the provider's own checks took out of its pages: nothing that matched.
    checked_out: int = 0
    size_estimate: int | None = None
    from_cache: bool = False

    @property
    def missing(self) -> int:
        return max(0, self.count - len(self.messages) - self.unread)

    @property
    def passed_over(self) -> int:
        return self.own_set_aside + self.unreceived_set_aside + self.checked_out

    @property
    def goes_on(self) -> bool:
        return (
            self.missing > 0
            and self.token is not None
            and len(self.pages) < self.pages_max + len(self.again)
            and (not self.hits_are_whole or self.passed_over < MAIL_PASSED_OVER_MAX)
        )

    @property
    def resume(self) -> str | None:
        """Where a later reading goes on: the provider's own token, a mark, None at the end."""
        *earlier, last = self.pages
        if last.whole and (self.token is None or not self.by_place):
            return self.token
        named = [*earlier[-1:], last] if last.by_place else [last]
        names = ",".join("".join(page.done) for page in named)
        return f"{_MARK}{names};{named[0].token or ''}"

    @property
    def page_size(self) -> int:
        """How many messages the next page is asked; the client applies its own ceiling."""
        if not self.hits_are_whole:
            return settings.api_max_items_per_request
        # What was passed over so far is the best guess of what lies ahead: a long run of
        # LIA's e-mails is read in few requests, a mailbox without any pays for none. Each
        # hit is a whole read there, so the guess stays within what the bound still allows.
        ahead = min(self.passed_over, MAIL_PASSED_OVER_MAX - self.passed_over)
        done_there = self.again[len(self.pages)] if len(self.pages) < len(self.again) else 0
        return done_there + self.missing + ahead

    def take(self, page: Mapping[str, Any]) -> None:
        """Read one page of the search, as the client answered it."""
        skipped = page.get(FIELD_SKIPPED_HITS) or 0
        self.skipped_hits += skipped
        if len(self.pages) >= len(self.again):
            # Of a page read again, both were counted the first time: twice, they would spend
            # the number asked and the bound before anything new was read.
            self.unread += skipped
            self.checked_out += page.get(FIELD_SET_ASIDE_ON_PAGE) or 0
        self.from_cache = self.from_cache or bool(page.get("from_cache"))
        if self.size_estimate is None:
            self.size_estimate = page.get("resultSizeEstimate")
        done, whole = self._hand_out(page.get("messages") or [])
        self.pages.append(_PageRead(self.token, self.by_place, done, whole))
        self.token = page.get("next_page_token") or None
        self.by_place = bool(page.get(FIELD_PAGE_TOKEN_COUNTS_PLACES))

    def _hand_out(self, hits: Sequence[Mapping[str, Any]]) -> tuple[list[str], bool]:
        """Hand out a page's messages, up to the number asked.

        Returns:
            The names of the messages of the page done with, and whether they are all it holds.
        """
        done: list[str] = []
        whole = True
        for hit in hits:
            name = _short_name(hit)
            if name is None:
                continue
            if name not in self.done:
                if self.missing == 0:
                    # The page is walked to its end: one done with may sit further down,
                    # below mail that arrived since.
                    whole = False
                    continue
                self.done.add(name)
                if self.leaves_out(hit):
                    self.own_set_aside += 1
                elif self.unasked(hit):
                    self.unreceived_set_aside += 1
                else:
                    self.messages.append(dict(hit))
            done.append(name)
        return done, whole


def _short_name(hit: Mapping[str, Any]) -> str | None:
    """What a mark calls a listed message: never its id, and None for one that has none.

    A draft is named by its handle: the id of its message changes each time it is saved.
    """
    identifier = hit.get(FIELD_MAILBOX_DRAFT_ID) or hit.get("id")
    if not identifier:
        return None
    return hashlib.sha256(str(identifier).encode("utf-8")).hexdigest()[:_SHORT_NAME_LENGTH]


def _continued(page_token: str | None) -> tuple[str | None, list[list[str]]]:
    """Where a reading goes on: a page's own token, and the messages done with of each page
    to read again from there.

    Raises:
        ValueError: A mark a model did not copy whole.
    """
    if not page_token or not page_token.startswith(_MARK):
        return page_token or None, []
    mark = _PAGES_READ_AGAIN.fullmatch(page_token)
    if mark is None:
        raise ValueError(PAGE_TOKEN_REFUSED)
    *pages, token = mark.groups()
    each_name = re.compile(rf".{{{_SHORT_NAME_LENGTH}}}")
    return token or None, [each_name.findall(names) for names in pages if names is not None]


async def _read_on(
    list_page: _ListPage,
    *,
    count: int,
    page_token: str | None,
    hits_are_whole: bool,
    leaves_out: Callable[[Mapping[str, Any]], bool],
    unasked: Callable[[Mapping[str, Any]], bool],
    pages_max: int = MAIL_SEARCH_PAGES_MAX,
) -> ReadableMail:
    """Read a listing, page after page, until it gave the number asked or its bound is met."""
    token, again = _continued(page_token)
    reading = _Reading(
        count=count,
        hits_are_whole=hits_are_whole,
        leaves_out=leaves_out,
        unasked=unasked,
        pages_max=pages_max,
        token=token,
        done={name for names in again for name in names},
        again=tuple(len(names) for names in again),
    )
    while True:
        reading.take(await list_page(reading.page_size, reading.token))
        if not reading.goes_on:
            break
    resume = reading.resume
    return ReadableMail(
        messages=reading.messages,
        own_set_aside=reading.own_set_aside,
        unreceived_set_aside=reading.unreceived_set_aside,
        skipped_hits=reading.skipped_hits,
        next_page_token=resume,
        size_estimate=reading.size_estimate,
        from_cache=reading.from_cache,
        stopped_short=resume is not None and reading.missing > 0,
    )


def _searched(
    client: EmailClientProtocol, query: str, *, use_cache: bool, headers_only: bool
) -> _ListPage:
    """The pages of a search, as the mailbox lists them."""

    async def list_page(size: int, token: str | None) -> Mapping[str, Any]:
        return await client.search_emails(
            query,
            max_results=size,
            use_cache=use_cache,
            page_token=token,
            headers_only=headers_only,
        )

    return list_page


def _nothing(_message: Mapping[str, Any]) -> bool:
    """What a reader leaves out that shows the mailbox as it is."""
    return False


def _unreceived(message: Mapping[str, Any], *, identity: OwnerIdentity) -> bool:
    """Whether the person wrote a message without receiving it: sent to others alone, a draft."""
    return not owner_received(mail_authorship(message, identity.owns_address))


def _not_received_by(identity: OwnerIdentity | None) -> Callable[[Mapping[str, Any]], bool]:
    """What a search of ``identity``'s received side passes over; nothing for every side.

    An identity that names no address cannot tell a note to oneself (Gmail labels it
    ``SENT``) from mail sent to others: nothing is set aside then, a note being never
    hidden on a guess.
    """
    if identity is None or not identity.addresses:
        return _nothing
    return partial(_unreceived, identity=identity)


async def search_readable_mail(
    client: EmailClientProtocol,
    query: str,
    *,
    count: int,
    lia_addresses: frozenset[str],
    page_token: str | None = None,
    use_cache: bool = True,
    headers_only: bool = False,
    received_by: OwnerIdentity | None = None,
) -> ReadableMail:
    """The first ``count`` messages of a search a model may read, past LIA's own.

    Args:
        client: The mailbox, open.
        query: The search, in the query every client translates.
        count: How many messages the reader wants, one at least.
        lia_addresses: The addresses of the account's mailbox for LIA
            (``lia_own_mail.lia_addresses_of``), empty when it has none; or
            :data:`COMMANDS_ALONE`.
        page_token: The ``next_page_token`` of an earlier reading, to continue it.
        use_cache: Whether the client may answer from its page cache.
        headers_only: Read no body, where the provider can leave it out.
        received_by: The person whose RECEIVED mail alone the search asks for: what they
            wrote without receiving it is passed over, their notes to themselves kept.
            None asks for every side.

    Returns:
        The messages, with what was left out on the way and whether more may match.

    Raises:
        ValueError: A token no reading handed.
        Exception: Whatever the client raises: a refused query, a refused token, an outage.
    """
    return await _read_on(
        _searched(client, query, use_cache=use_cache, headers_only=headers_only),
        count=count,
        page_token=page_token,
        hits_are_whole=client.SEARCH_HITS_ARE_WHOLE,
        leaves_out=partial(is_lia_traffic, lia_addresses=lia_addresses),
        unasked=_not_received_by(received_by),
    )


async def search_shown_mail(
    client: EmailClientProtocol,
    query: str,
    *,
    count: int,
    page_token: str | None = None,
    use_cache: bool = True,
    headers_only: bool = False,
) -> ReadableMail:
    """One page of a search as the mailbox lists it, for a view of the person's own.

    Nothing is left out, LIA's own e-mails included, and a thin page stays thin: the person
    turns the pages. It costs one request, plus the page or two a word search on Microsoft
    Graph must read again to go on.

    Args:
        client: The mailbox, open.
        query: The search, in the query every client translates.
        count: How many messages the view shows, one at least.
        page_token: The ``next_page_token`` of the page before.
        use_cache: Whether the client may answer from its page cache.
        headers_only: Read no body, where the provider can leave it out.

    Returns:
        The messages, and the token of the next page.

    Raises:
        ValueError: A token no reading handed.
        Exception: Whatever the client raises: a refused query, a refused token, an outage.
    """
    return await _read_on(
        _searched(client, query, use_cache=use_cache, headers_only=headers_only),
        count=count,
        page_token=page_token,
        # Asked for what the view shows, whatever a message costs to list.
        hits_are_whole=True,
        leaves_out=_nothing,
        unasked=_nothing,
        pages_max=1,
    )


async def search_mailbox_drafts(
    client: EmailClientProtocol,
    query: str,
    *,
    count: int,
    page_token: str | None = None,
    headers_only: bool = False,
) -> ReadableMail:
    """The first ``count`` of the person's own drafts a search names.

    Nothing of LIA's is looked for: what sits there is the person's. What comes back thin is a
    page the provider checked after its search (a recipient AND a date, on Graph).

    Args:
        client: The mailbox, open.
        query: The search, in the query every client translates; empty for every draft.
        count: How many drafts the reader wants, one at least.
        page_token: The ``next_page_token`` of an earlier reading, to continue it.
        headers_only: Read no body, where the provider can leave it out.

    Returns:
        The drafts, each with its handle, and whether more may match.

    Raises:
        ValueError: A token no reading handed.
        Exception: Whatever the client raises: a refused query, a refused token, an outage.
    """

    async def list_page(size: int, token: str | None) -> Mapping[str, Any]:
        return await client.list_drafts(
            query=query, max_results=size, page_token=token, headers_only=headers_only
        )

    return await _read_on(
        list_page,
        count=count,
        page_token=page_token,
        # A draft is listed with its body wherever one asks for it: never a full page.
        hits_are_whole=True,
        leaves_out=_nothing,
        unasked=_nothing,
    )


class MessageGone(Exception):
    """A message named earlier was deleted for good before it was read."""


async def latest_readable_mail[T](
    newest_first: Sequence[T],
    read: Callable[[T], Awaitable[dict[str, Any] | None]],
    *,
    count: int,
    lia_addresses: frozenset[str],
    takes_a_place: Callable[[Mapping[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """The first ``count`` messages of a list a model may read, past LIA's own.

    Messages are read one at a time and no further than the number asked: LIA's own e-mails
    that arrived last take no place among them, nor does one deleted since it was named;
    one nobody could read keeps its own.

    Args:
        newest_first: What names each message, the newest first.
        read: Reads one of them; None when it could not be, :class:`MessageGone` raised
            when there is nothing left to read.
        count: How many messages the reader wants.
        lia_addresses: The addresses of the account's mailbox for LIA; empty when it has none.
        takes_a_place: Whether a message is one of the ``count`` asked. One that is not is
            handed all the same, in its order, and the reading goes on past it. None counts
            every message.

    Returns:
        The messages, the newest first.
    """
    messages: list[dict[str, Any]] = []
    placed = 0
    for named in newest_first[: count + MAIL_PASSED_OVER_MAX]:
        if placed >= count:
            break
        try:
            message = await read(named)
        except MessageGone:
            continue
        if not message:
            placed += 1
        elif not is_lia_traffic(message, lia_addresses):
            messages.append(message)
            placed += takes_a_place is None or takes_a_place(message)
    return messages

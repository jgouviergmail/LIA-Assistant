"""One page of an iCloud listing, and the token that continues it (ADR-427 amendment 2026-12-25).

IMAP has no cursor: a page is cut here, out of the whole folder's search. It used to be cut at
an offset into the newest-first order, and what left the folder between two pages (« archive
these ») hid as many messages from the next one, without a word. A UID never changes in a
folder and only grows (RFC 3501 §2.3.1.1), so a page's token is the id of the last message it
listed, and the next page is what lies below it: whatever left the folder since, that message
included, and whatever arrived.

The three listings of the client are cut here — a search, the ids a query lists, the drafts —
and cost what they did: one SEARCH, then the messages of the page. The order is the UIDs' own,
read as numbers.
"""

from __future__ import annotations

from collections import UserString
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from imap_tools import MailBox, MailMessage

from src.domains.connectors.clients.apple_imap import search_uids
from src.domains.connectors.clients.mail_folders import PAGE_TOKEN_REFUSED
from src.domains.connectors.clients.normalizers.imap_handles import (
    MessageLocation,
    message_handle,
    read_message_handle,
)


@dataclass(frozen=True, slots=True)
class ListedPage:
    """The messages one page lists, before any is read.

    Attributes:
        uids: Their UIDs in the folder, the newest first.
        next_page_token: The id of the last one, when others lie below it; else None.
        total: How many messages of the folder answer the search, every page together.
    """

    uids: list[str]
    next_page_token: str | None
    total: int


def listed_up_to(page_token: str | None) -> MessageLocation | None:
    """The last message an earlier page listed, read before any session is opened.

    Args:
        page_token: The ``next_page_token`` of that page; empty for the first one.

    Returns:
        Where that message is, or None for the first page.

    Raises:
        ValueError: Anything else, an offset of before included: read as page one, it would
            tell the same messages as the next ones.
    """
    if not page_token:
        return None
    last = read_message_handle(page_token)
    if last is None or last.scope_digest is None:
        raise ValueError(PAGE_TOKEN_REFUSED)
    return last


def page_below(
    mailbox: MailBox,
    criteria: UserString,
    *,
    folder: str,
    scope: str,
    last: MessageLocation | None,
    size: int,
) -> ListedPage:
    """The next ``size`` messages of the selected folder, below the last one listed.

    Args:
        mailbox: An open session, the folder selected.
        criteria: The search, as the library writes it for IMAP.
        folder: The folder's name.
        scope: What binds a UID to this account and this folder as it is now numbered
            (``apple_imap.mailbox_scope``).
        last: What :func:`listed_up_to` read of the page's token.
        size: How many messages the page may hold.

    Returns:
        The page's UIDs, the next page's token and the exact total.

    Raises:
        ValueError: A token of another folder or account, or of a folder numbered anew since;
            words the server refuses to search (``apple_imap.search_uids``).
    """
    if last is not None and last.scope_digest != scope:
        raise ValueError(PAGE_TOKEN_REFUSED)
    found = sorted(search_uids(mailbox, criteria), key=int, reverse=True)
    left = found if last is None else [uid for uid in found if int(uid) < int(last.uid)]
    page = left[:size]
    goes_on = bool(page) and len(left) > len(page)
    return ListedPage(
        uids=page,
        next_page_token=message_handle(folder, page[-1], scope=scope) if goes_on else None,
        total=len(found),
    )


def read_listed(
    mailbox: MailBox, uids: Sequence[str], *, headers_only: bool, in_one_command: bool = False
) -> Iterator[MailMessage]:
    """The messages of a page, the newest first; one gone since the search is passed over.

    Args:
        mailbox: The session the page was listed in.
        uids: The page's UIDs, the newest first.
        headers_only: Leave the bodies out.
        in_one_command: Read them together, held whole meanwhile, rather than one by one.

    Yields:
        Each message, unread ones left so.
    """
    # Handed no UID, the library searches the folder again and reads whatever it holds.
    if uids:
        yield from mailbox.fetch(
            uid_list=uids[::-1],
            reverse=True,
            mark_seen=False,
            headers_only=headers_only,
            bulk=in_one_command,
        )


__all__ = ["ListedPage", "listed_up_to", "page_below", "read_listed"]

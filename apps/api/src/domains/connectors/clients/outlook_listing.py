"""One page of an Outlook listing, and the token that continues it (ADR-427 amendment 2026-12-25).

Graph continues a listing by a link that counts places (``$skip``): what left the mailbox
between two pages (« archive these ») hid as many messages from the next one, without a word.
A listing sorted by date needs no count. A page of it is a range of whole seconds, and its
token the instant all the rest came before: the next request is the same one, bounded there
(:meth:`GraphMailQuery.before`). A page ends between two seconds, never inside one: nothing
would tell which messages of that second it held. It is therefore asked for one message more
than wanted, and the second of the last one listed is left to the next page.

Two listings have no such instant and go on by Graph's own link, which their page says
(``counts_places``): a word search, which Graph orders itself and takes with no filter, and a
second that holds more messages than a page, until the listing is past it.

A link is followed whole, as Graph asks, and on the Graph host alone: the request carries the
person's bearer token, and a model can hand back any string.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, Protocol
from urllib.parse import urlsplit

import structlog

from src.domains.connectors.clients.mail_folders import EXCLUDES_ITS_FOLDER, PAGE_TOKEN_REFUSED
from src.domains.connectors.clients.normalizers.graph_mail_query import (
    GraphMailQuery,
    graph_instant,
    graph_stamp,
)
from src.domains.connectors.clients.path_segments import path_segment
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)

#: Every folder of the mailbox, Deleted Items included: Gmail's ``in:anywhere``.
_WHOLE_MAILBOX: Final = "/me/messages"
#: Where a dated listing goes on: the instant the rest came before, then the id of the folder
#: of the person's own it reads, found once. No Graph link opens so.
_CURSOR: Final = re.compile(
    r"before=([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)(?:;(\S+))?"
)


@dataclass(frozen=True, slots=True)
class GraphPage:
    """One page of a listing.

    Attributes:
        messages: The messages, as Graph returned them.
        size_estimate: Graph's ``@odata.count``, when it states one.
        next_page_token: Continues the listing; None at its end.
        counts_places: Whether that token counts places: what leaves the mailbox before it is
            followed hides as many messages from the next page.
    """

    messages: list[dict[str, Any]]
    size_estimate: int | None
    next_page_token: str | None
    counts_places: bool = False


class _OutlookListingHost(Protocol):
    """What the mixin needs from its host."""

    api_base_url: str

    async def _make_request(
        self, method: str, endpoint: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]: ...

    async def _make_request_full_url(self, method: str, url: str) -> dict[str, Any]: ...

    async def _folder_id(self, name: str) -> str: ...

    async def _listed_folder(
        self, translated: GraphMailQuery, folder_id: str | None
    ) -> tuple[str, str | None]: ...


class OutlookListingMixin:
    """The pages of a Graph listing: a search, the ids a query lists, the drafts."""

    async def _listing(
        self: _OutlookListingHost,
        translated: GraphMailQuery,
        top: int,
        page_token: str | None,
        select: str,
    ) -> GraphPage:
        """One page of a listing: the first one, or the one a token names.

        One request, and a second one only where a single second holds more messages than
        the page may.

        Args:
            translated: The query as Graph will be asked it.
            top: The page size the caller is allowed: the per-request ceiling for a search, a
                provider's page for an internal listing of ids.
            page_token: The ``next_page_token`` of an earlier page; empty for the first one.
            select: The fields read of each message.

        Returns:
            The page, ``top`` messages at most.

        Raises:
            ValueError: A query that excludes the folder it reads, or a token that names no
                page of this listing: read as page one, it would tell the same messages as
                the next ones.
            MailFolderLookupError: A folder of the person's own no folder, or several,
                answer to.
        """
        if translated.excludes_its_folder:
            raise ValueError(EXCLUDES_ITS_FOLDER)
        folder_id: str | None = None
        if page_token:
            cursor = _read_cursor(page_token)
            if cursor is None:
                if not _on_this_api(page_token, self.api_base_url):
                    raise ValueError(PAGE_TOKEN_REFUSED)
                continued = await self._make_request_full_url("GET", page_token)
                return _page_of(continued, translated.sorted_on)
            if translated.sorted_on is None:
                raise ValueError(PAGE_TOKEN_REFUSED)
            before, folder_id = cursor
            translated = translated.before(before)
        endpoint, folder_id = await self._listed_folder(translated, folder_id)

        async def ask(size: int) -> dict[str, Any]:
            params: dict[str, Any] = {"$top": size, "$select": select, **translated.params}
            logger.debug("outlook_listing_request", endpoint=endpoint, params=params)
            return await self._make_request("GET", endpoint, params)

        if translated.sorted_on is None:
            return _page_of(await ask(top), None)
        page = _page_of(await ask(top + 1), translated.sorted_on, folder_id=folder_id, top=top)
        if len(page.messages) > top:
            # One second fills it and more: Graph's own link alone goes on from inside it.
            page = _page_of(await ask(top), None)
        return page

    async def _listed_folder(
        self: _OutlookListingHost, translated: GraphMailQuery, folder_id: str | None
    ) -> tuple[str, str | None]:
        """Where a query's messages are listed, and the folder of the person's own it reads.

        Args:
            translated: The query.
            folder_id: The id an earlier page found that folder by: finding one again walks
                every folder of the mailbox. It comes back through a model, so it is quoted.

        Returns:
            The endpoint, and that folder's id; None for a place Graph knows by name.
        """
        if translated.reads_whole_mailbox:
            return _WHOLE_MAILBOX, None
        if translated.folder_name is None:
            return f"/me/mailFolders/{translated.folder}/messages", None
        found = folder_id or await self._folder_id(translated.folder_name)
        segment = path_segment(found, connector_type=ConnectorType.MICROSOFT_OUTLOOK)
        return f"/me/mailFolders/{segment}/messages", found


def _on_this_api(url: str, api_base_url: str) -> bool:
    """Whether ``url`` is a continuation of THIS API: same scheme, same host, under its path.

    Decided on the parsed url, never on a string prefix (a prefix check is only as safe as the
    path the base happens to carry).
    """
    base = urlsplit(api_base_url)
    try:
        candidate = urlsplit(url)
    except ValueError:
        return False
    return (
        candidate.scheme == base.scheme
        and candidate.netloc == base.netloc
        and candidate.path.startswith(base.path.rstrip("/") + "/")
    )


def _read_cursor(page_token: str) -> tuple[datetime, str | None] | None:
    """The instant and the folder a token of a dated listing names; None for any other text."""
    read = _CURSOR.fullmatch(page_token)
    before = graph_instant(read[1]) if read else None
    return None if read is None or before is None else (before, read[2])


def _page_of(
    response: dict[str, Any],
    sorted_on: str | None,
    *,
    folder_id: str | None = None,
    top: int | None = None,
) -> GraphPage:
    """The page an answer of Graph amounts to, cut where its last second begins if it goes on.

    Args:
        response: Graph's answer.
        sorted_on: The date the listing sorts on; None for one Graph orders itself.
        folder_id: The folder of the person's own it reads, for the next request.
        top: How many messages the page may hold, when one more was asked.

    Returns:
        The page. Where no instant tells where it ends, the whole answer with Graph's link:
        more than ``top`` messages when a single second fills it.
    """
    messages: list[dict[str, Any]] = response.get("value") or []
    link: str | None = response.get("@odata.nextLink") or None
    estimate: int | None = response.get("@odata.count")
    goes_on = link is not None or (top is not None and len(messages) > top)
    if goes_on and sorted_on is not None and (cut := _whole_seconds(messages, sorted_on)):
        kept, before = cut
        cursor = f"before={graph_stamp(before)}"
        return GraphPage(kept, estimate, f"{cursor};{folder_id}" if folder_id else cursor)
    return GraphPage(messages, estimate, link, counts_places=link is not None)


def _whole_seconds(
    messages: Sequence[dict[str, Any]], sorted_on: str
) -> tuple[list[dict[str, Any]], datetime] | None:
    """The messages newer than the last second listed, and the instant that second ends.

    A date is read to the second: Graph writes no finer one, and files finer ones.

    Returns:
        None when nothing tells where the page ends: no message, a last one without a date,
        or one second all along.
    """
    instants = [graph_instant(message.get(sorted_on)) for message in messages]
    last = instants[-1] if instants else None
    if last is None:
        return None
    before = last.replace(microsecond=0) + timedelta(seconds=1)
    kept = [
        message
        for message, instant in zip(messages, instants, strict=True)
        if instant is None or instant >= before
    ]
    return (kept, before) if kept else None


__all__ = ["GraphPage", "OutlookListingMixin"]

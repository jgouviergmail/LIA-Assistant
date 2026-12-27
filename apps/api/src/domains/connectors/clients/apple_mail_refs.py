"""Which messages an iCloud query lists, newest first: one UID SEARCH, nothing fetched.

Mixed into ``AppleEmailClient`` (``mail_refs``); out of ``apple_email_client.py``, which is
close to its size cap. The folder is the one the search reads (``search_folder``), the query
is translated as the search translates it (``parse_imap_query``), the ids are the search's
own (``message_handle`` under the SELECT's UIDVALIDITY), and a page is cut and continued like
the search's own (``apple_listing``).
"""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from imap_tools import MailBox

from src.core.constants import MAIL_REFS_PAGE_MAX
from src.domains.connectors.clients.apple_imap import (
    authenticated_imap_mailbox,
    mailbox_scope,
    search_folder,
)
from src.domains.connectors.clients.apple_listing import listed_up_to, page_below
from src.domains.connectors.clients.mail_folders import EXCLUDES_ITS_FOLDER
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.connectors.clients.normalizers.email_normalizer import parse_imap_query
from src.domains.connectors.clients.normalizers.imap_handles import (
    MessageLocation,
    message_handle,
)
from src.domains.connectors.schemas import AppleCredentials


class _AppleRefsHost(Protocol):
    """What the mixin needs from its host."""

    credentials: AppleCredentials

    async def _execute_with_retry(
        self, operation: str, func: Any, *args: Any, max_retries: int = 3, **kwargs: Any
    ) -> Any: ...

    def _check_imap_auth_error(self, error: Exception) -> None: ...


class AppleMailRefsMixin:
    """The ids an iCloud listing holds."""

    async def list_message_refs(
        self: _AppleRefsHost,
        query: str,
        *,
        max_results: int,
        page_token: str | None = None,
    ) -> MessageRefsPage:
        """The ids ``query`` lists, newest first, from one UID SEARCH.

        An internal read: a page of at most ``MAIL_REFS_PAGE_MAX``, never the agents'
        per-request ceiling.

        Args:
            query: Gmail-style query, translated to IMAP criteria.
            max_results: Page size, at most ``MAIL_REFS_PAGE_MAX``.
            page_token: The ``next_page_token`` of a previous page.

        Returns:
            The page's ids and the next page's token.

        Raises:
            ValueError: A query that excludes the folder it reads, or a token that names no
                page of it.
            MailFolderLookupError: A folder of the person's own no folder, or several,
                answer to.
        """
        page: MessageRefsPage = await self._execute_with_retry(
            "list_message_refs",
            _list_refs,
            self,
            query,
            min(max_results, MAIL_REFS_PAGE_MAX),
            listed_up_to(page_token),
        )
        return page


async def _list_refs(
    host: _AppleRefsHost, query: str, size: int, last: MessageLocation | None
) -> MessageRefsPage:
    parsed = parse_imap_query(query)
    if parsed.excludes_its_folder:
        raise ValueError(EXCLUDES_ITS_FOLDER)

    def _search() -> MessageRefsPage:
        try:
            with authenticated_imap_mailbox(
                MailBox, host.credentials.apple_id, host.credentials.app_password
            ) as mailbox:
                folder = search_folder(mailbox, parsed.folder)
                if folder != "INBOX":
                    mailbox.folder.set(folder)
                scope = mailbox_scope(mailbox, folder, host.credentials.apple_id)
                page = page_below(
                    mailbox, parsed.criteria, folder=folder, scope=scope, last=last, size=size
                )
                return MessageRefsPage(
                    ids=tuple(message_handle(folder, uid, scope=scope) for uid in page.uids),
                    next_page_token=page.next_page_token,
                )
        except Exception as error:
            host._check_imap_auth_error(error)
            raise

    return await asyncio.to_thread(_search)

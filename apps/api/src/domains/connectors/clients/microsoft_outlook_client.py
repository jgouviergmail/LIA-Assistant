"""
Microsoft Outlook (Graph API) client for email operations.

Provides email search, read, send, reply, forward, and trash operations
via Microsoft Graph API v1.0. Implements the same interface as GoogleGmailClient
for transparent provider switching.

API Reference:
- https://learn.microsoft.com/en-us/graph/api/resources/mail-api-overview

Scopes required:
- Mail.Read, Mail.ReadWrite, Mail.Send
"""

import asyncio
import base64
from collections import deque
from collections.abc import Collection, Sequence
from dataclasses import replace
from typing import Any, ClassVar
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import (
    MAIL_REFS_PAGE_MAX,
    MICROSOFT_MAIL_FOLDERS_PAGE_SIZE,
    OUTLOOK_INLINE_ATTACHMENT_MAX_BYTES,
)
from src.core.exceptions import ConnectorAPIError
from src.core.field_names import (
    FIELD_CACHED_AT,
    FIELD_PAGE_TOKEN_COUNTS_PLACES,
    FIELD_SET_ASIDE_ON_PAGE,
)
from src.core.mail_vocabulary import SENT_LABEL, add_label
from src.domains.connectors.clients.base_google_client import apply_max_items_limit
from src.domains.connectors.clients.base_microsoft_client import BaseMicrosoftClient
from src.domains.connectors.clients.email_attachments import (
    EmailAttachmentContent,
    EmailAttachmentNotFoundError,
    attachment_mime,
    ensure_within_bound,
    select_attachment,
)
from src.domains.connectors.clients.email_compose import forwarded_body, quoted_reply
from src.domains.connectors.clients.mail_folders import (
    MailFolder,
    MailFolderNotFoundError,
    find_mail_folder,
    mail_folders_named,
)
from src.domains.connectors.clients.mail_inline_images import InlineBudget, content_id_of
from src.domains.connectors.clients.mail_read_state import (
    unique_ids,
)
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.connectors.clients.normalizers.graph_mail_query import (
    GRAPH_SENT_FOLDER,
    GraphMailQuery,
    graph_mail_query,
    well_known_folder,
)
from src.domains.connectors.clients.normalizers.microsoft_email_normalizer import (
    GRAPH_SYSTEM_FOLDERS,
    build_graph_recipients,
    graph_file_attachment,
    normalize_graph_folder,
    normalize_graph_message,
)
from src.domains.connectors.clients.outlook_cache_generation import OutlookCacheGenerationMixin
from src.domains.connectors.clients.outlook_conversation_mixin import OutlookConversationMixin
from src.domains.connectors.clients.outlook_drafts_mixin import OutlookDraftsMixin
from src.domains.connectors.clients.outlook_listing import GraphPage, OutlookListingMixin
from src.domains.connectors.clients.outlook_mailbox_acts_mixin import OutlookMailboxActsMixin
from src.domains.connectors.clients.outlook_mailbox_settings_mixin import (
    OutlookMailboxSettingsMixin,
)
from src.domains.connectors.clients.outlook_message_reads import OutlookMessageReadsMixin
from src.domains.connectors.clients.path_segments import path_segment
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.email.outgoing import OutgoingAttachment

logger = structlog.get_logger(__name__)


def _segment(graph_id: str) -> str:
    """An id handed in (a message, an attachment) as ONE segment of a Graph URL path."""
    return path_segment(graph_id, connector_type=ConnectorType.MICROSOFT_OUTLOOK)


# Default fields to request from Microsoft Graph (performance optimization)
#: What is read of an attachment to find a message's own images; ``contentId`` needs its cast.
_INLINE_ATTACHMENT_FIELDS = "id,contentType,size,isInline,microsoft.graph.fileAttachment/contentId"


#: A listing's row: ``internetMessageId`` finds a message again once a move renamed it;
#: ``parentFolderId`` sets an excluded folder aside, and tells what the person sent, when
#: every folder is read.
_MESSAGE_LIST_SELECT_FIELDS = (
    "id,conversationId,internetMessageId,subject,from,toRecipients,ccRecipients,bccRecipients,"
    "bodyPreview,receivedDateTime,isRead,hasAttachments,flag,importance,parentFolderId"
)
#: What a listing of ids reads: the id, and the scalars a page check may read — no word.
_MESSAGE_REF_FIELDS = "id,receivedDateTime,isRead,hasAttachments,flag,importance,parentFolderId"

# What a folder walk reads of each folder: its id, its name, whether it has children,
# and what it leaves unread.
_FOLDER_WALK_FIELDS = "id,displayName,childFolderCount,unreadItemCount"


class MicrosoftOutlookClient(
    OutlookCacheGenerationMixin,
    OutlookMessageReadsMixin,
    OutlookMailboxSettingsMixin,
    OutlookMailboxActsMixin,
    OutlookDraftsMixin,
    OutlookListingMixin,
    OutlookConversationMixin,
    BaseMicrosoftClient,
):
    """
    Microsoft Outlook email client via Graph API.

    Implements EmailClientProtocol (structural typing) for transparent
    provider switching with GoogleGmailClient and AppleEmailClient.

    Example:
        >>> client = MicrosoftOutlookClient(user_id, credentials, connector_service)
        >>> results = await client.search_emails("from:john subject:meeting")
        >>> for msg in results["messages"]:
        ...     print(msg["subject"])
    """

    connector_type = ConnectorType.MICROSOFT_OUTLOOK
    # A file rides INSIDE the send request (an upload session is not built).
    OUTGOING_FILE_MAX_BYTES: ClassVar[int] = OUTLOOK_INLINE_ATTACHMENT_MAX_BYTES
    # The Graph listing selects bodyPreview, never body nor attachments.
    SEARCH_HITS_ARE_WHOLE: ClassVar[bool] = False
    # Graph gives a moved message another id (no immutable id is asked for).
    MESSAGE_ID_SURVIVES_A_MOVE: ClassVar[bool] = False

    def __init__(
        self,
        user_id: UUID,
        credentials: ConnectorCredentials,
        connector_service: Any,
    ) -> None:
        """Initialize Microsoft Outlook client."""
        super().__init__(user_id, credentials, connector_service)
        #: The well-known folders found so far, by role: a folder keeps its id.
        self._known_folders: dict[str, str] = {}

    async def _mail_cache(self) -> Any:
        """The message copies' cache client: the generation lives beside them (ADR-414)."""
        return await get_redis_cache()

    # =========================================================================
    # SEARCH & RETRIEVAL
    # =========================================================================

    async def search_emails(
        self,
        query: str,
        max_results: int = settings.emails_tool_default_max_results,
        fields: list[str] | None = None,
        use_cache: bool = True,
        page_token: str | None = None,
        headers_only: bool = False,
    ) -> dict[str, Any]:
        """
        Search emails using Microsoft Graph.

        Translates the Gmail-style query into ONE request Graph accepts
        (``graph_mail_query``, RC3.1): a ``$search`` when words or people name
        the mail — the dates and the read state KQL cannot carry are then
        checked on the page —, otherwise a ``$filter`` led by the reception
        date. Folders are routed by endpoint (``/me/mailFolders/{id}/messages``):
        a well-known one by its Graph id, a folder of the person's own found
        among the mailbox's folders (``mail_folders``), never the inbox in its
        place. ``in:anywhere`` reads every folder (``/me/messages``), the
        folders it excludes set aside on the page and the Sent one's messages
        said to be the person's (:meth:`_scoped`).

        Args:
            query: Gmail-style query string (translated to KQL/OData). A
                continuation re-reads its conditions from it, as Gmail re-reads
                its ``q``.
            max_results: Maximum results to return.
            fields: Field projection (unused, kept for interface compatibility).
            use_cache: Whether to use cache (unused, kept for interface compatibility).
            page_token: The ``next_page_token`` of a previous page: the instant
                the rest came before, or Graph's own ``@odata.nextLink`` where
                nothing else goes on (``outlook_listing``), accepted ONLY on the
                Graph host.
            headers_only: Accepted for provider parity; the Graph listing already
                selects ``bodyPreview`` and never ``body``.

        Returns:
            Dict with the normalised ``messages`` list, ``resultSizeEstimate``
            (Graph's ``@odata.count`` when the response carries one, else
            ``None`` — never the page size, ADR-185), ``next_page_token`` —
            with ``page_token_counts_places`` where it does —, and
            ``set_aside_on_page`` when a page check set messages aside.

        Raises:
            ValueError: A ``page_token`` that names no page of this search, a
                date operator whose value is not a date, or a query that
                excludes the folder it reads.
            MailFolderLookupError: A folder the query names that no folder, or
                several, of the mailbox answer to; or a folder it excludes from
                every folder that a listing cut short could not see.
        """
        translated = await self._scoped(graph_mail_query(query), tells_sent=True)
        listed = await self._listing(
            translated, apply_max_items_limit(max_results), page_token, _MESSAGE_LIST_SELECT_FIELDS
        )
        return self._search_page(listed, query, translated)

    async def list_message_refs(
        self,
        query: str,
        *,
        max_results: int,
        page_token: str | None = None,
    ) -> MessageRefsPage:
        """The ids ``query`` lists, newest first, selecting no word of a message.

        An internal read: a page of at most ``MAIL_REFS_PAGE_MAX``, never the agents'
        per-request ceiling. The page is checked like a search page
        (``GraphMailQuery.screen``), so it selects the few scalar fields a check may
        read, and it is continued like one (``outlook_listing``).

        Args:
            query: Gmail-style query string (translated to KQL/OData).
            max_results: Page size, at most ``MAIL_REFS_PAGE_MAX``.
            page_token: The ``next_page_token`` of a previous page.

        Returns:
            The page's ids and the next page's token.

        Raises:
            ValueError: As :meth:`search_emails`.
            MailFolderLookupError: As :meth:`search_emails`.
        """
        translated = await self._scoped(graph_mail_query(query))
        listed = await self._listing(
            translated, min(max_results, MAIL_REFS_PAGE_MAX), page_token, _MESSAGE_REF_FIELDS
        )
        kept, _set_aside = translated.screen(listed.messages)
        return MessageRefsPage(
            ids=tuple(str(message["id"]) for message in kept if message.get("id")),
            next_page_token=listed.next_page_token,
        )

    async def _scoped(
        self, translated: GraphMailQuery, *, tells_sent: bool = False
    ) -> GraphMailQuery:
        """The query, with the folders it must tell apart when it reads every folder.

        ``/me/messages`` spans the whole mailbox, Deleted Items included, and the
        request carries no folder condition (KQL documents none): a folder the query
        excludes is found by its id — a well-known one by its role, a folder of the
        person's own by its name, every folder of that name — and its messages are set
        aside on each page (:meth:`GraphMailQuery.outside`). Reading one folder already
        excludes the rest.

        Args:
            translated: The query as Graph will be asked it.
            tells_sent: Whether each message is to say if the person sent it
                (:meth:`GraphMailQuery.was_sent`): a listing of ids has no use for it.

        Returns:
            The query itself when it reads one folder.

        Raises:
            MailFolderNotFoundError: As :meth:`_own_folder_ids`.
        """
        if not translated.reads_whole_mailbox:
            return translated
        roles = {name: well_known_folder(name) for name in translated.excluded_folders}
        excluded = {role for role in roles.values() if role is not None}
        asked = excluded | ({GRAPH_SENT_FOLDER} if tells_sent else set())
        known = await self._well_known_folder_ids(asked)
        own = await self._own_folder_ids([name for name, role in roles.items() if role is None])
        aside = own | {known[role] for role in excluded if role in known}
        return replace(translated.outside(aside), sent_folder_id=known.get(GRAPH_SENT_FOLDER))

    async def _own_folder_ids(self, names: Sequence[str]) -> set[str]:
        """The ids of every folder of the person's own that ``names`` designate.

        Raises:
            MailFolderNotFoundError: A name a folder listing cut short could not see:
                its folder may hold the very mail excluded, so the request is refused
                rather than served.
        """
        if not names:
            return set()
        folders, complete = await self.list_folders()
        ids: set[str] = set()
        for name in names:
            named = mail_folders_named(folders, name)
            if not named and not complete:
                raise MailFolderNotFoundError(
                    name, [folder.path for folder in folders], complete=False
                )
            ids.update(folder.folder_id for folder in named)
        return ids

    async def _well_known_folder_ids(self, names: Collection[str]) -> dict[str, str]:
        """The Graph ids of these well-known folders, by name, read together.

        A folder keeps its id, so each is asked once in the life of the client, however many
        pages are read. One the mailbox never created is absent, and asked again next time;
        any other failure stops the reading, siblings cancelled.
        """
        unknown = [name for name in names if name not in self._known_folders]
        try:
            async with asyncio.TaskGroup() as group:
                reads = {
                    name: group.create_task(self._well_known_folder_id(name)) for name in unknown
                }
        except* Exception as failures:
            # Raised as ITSELF, the failure stays classifiable by its type.
            raise failures.exceptions[0] from None
        self._known_folders.update(
            {name: found for name, read in reads.items() if (found := read.result())}
        )
        return {name: self._known_folders[name] for name in names if name in self._known_folders}

    async def _well_known_folder_id(self, name: str) -> str | None:
        """The Graph id of a well-known folder; None when the mailbox never created it.

        A folder the mailbox never created (no archive yet) answers 404; any other
        failure stops the reading.
        """
        try:
            folder = await self._make_request("GET", f"/me/mailFolders/{name}", {"$select": "id"})
        except ConnectorAPIError as refused:
            if refused.upstream_status_code == 404:
                return None
            raise
        folder_id = folder.get("id")
        return str(folder_id) if folder_id else None

    async def _folder_id(self, name: str) -> str:
        """The Graph id of the folder of the person's own a query names.

        Raises:
            MailFolderLookupError: No folder, or several, answer to ``name``.
        """
        folders, complete = await self.list_folders()
        return find_mail_folder(folders, name, complete=complete).folder_id

    async def list_folders(self) -> tuple[list[MailFolder], bool]:
        """The mailbox's folders, their paths built level by level, and whether all were read.

        Graph lists one level at a time (``childFolders``) in pages of its own
        size; the walk stops at ``outlook_mail_folders_walk_max`` folders — an
        internal read, never the agent-facing item ceiling.
        """
        budget = settings.outlook_mail_folders_walk_max
        folders: list[MailFolder] = []
        pending: deque[tuple[str, str]] = deque([("/me/mailFolders", "")])
        next_link: str | None = None
        while pending and len(folders) < budget:
            endpoint, parent = pending.popleft()
            response = await self._make_request(
                "GET",
                endpoint,
                {"$top": MICROSOFT_MAIL_FOLDERS_PAGE_SIZE, "$select": _FOLDER_WALK_FIELDS},
            )
            while True:
                for raw in response.get("value", []):
                    name = str(raw.get("displayName") or "")
                    path = f"{parent}/{name}" if parent else name
                    unread = raw.get("unreadItemCount")
                    folders.append(MailFolder(str(raw.get("id") or ""), path, name, unread))
                    if raw.get("childFolderCount"):
                        pending.append((f"/me/mailFolders/{raw.get('id')}/childFolders", path))
                next_link = response.get("@odata.nextLink")
                if not next_link or len(folders) >= budget:
                    break
                response = await self._make_request_full_url("GET", next_link)
        complete = not pending and not next_link and len(folders) <= budget
        return folders[:budget], complete

    def _search_page(
        self, listed: GraphPage, query: str, translated: GraphMailQuery
    ) -> dict[str, Any]:
        """Shape one page of a Graph listing — first page and continuations alike.

        A message the person sent says so (ADR-412): Graph writes no such word, and the
        folder it sits in vouches for it (:meth:`GraphMailQuery.was_sent`).
        """
        kept, set_aside = translated.screen(listed.messages)
        messages = []
        for hit in kept:
            message = normalize_graph_message(hit)
            if translated.was_sent(hit):
                add_label(message, SENT_LABEL)
            messages.append(message)

        logger.info(
            "outlook_search_emails",
            user_id=str(self.user_id),
            query_length=len(query) if query else 0,
            results_count=len(messages),
            set_aside_on_page=set_aside,
        )

        # Graph reads are always live: the freshness metadata is stated
        # explicitly so every email provider answers the same contract
        # (see GoogleGmailClient / AppleEmailClient).
        # ADR-185: a count is exact or does not exist. Graph states a total only
        # when asked (``@odata.count``); the page size is neither an estimate nor
        # a total, so it is never published as one.
        page: dict[str, Any] = {
            "messages": messages,
            "resultSizeEstimate": listed.size_estimate,
            "next_page_token": listed.next_page_token,
            "from_cache": False,
            FIELD_CACHED_AT: None,
        }
        if listed.counts_places:
            page[FIELD_PAGE_TOKEN_COUNTS_PLACES] = True
        if set_aside:
            # A thin page is not the whole answer: say so (RC3.1).
            page[FIELD_SET_ASIDE_ON_PAGE] = set_aside
        return page

    async def read_inline_images(
        self, message_id: str, cids: set[str], budget: InlineBudget
    ) -> None:
        """Read into ``budget`` the images of a message its HTML names.

        ``contentId`` is a ``fileAttachment``'s own: Graph selects it by its cast. The
        listing leaves ``contentBytes`` out, so a part past the budget is never read.
        """
        message = _segment(message_id)
        listing = await self._make_request(
            "GET",
            f"/me/messages/{message}/attachments",
            {"$select": _INLINE_ATTACHMENT_FIELDS},
        )
        for item in listing.get("value", []):
            cid = content_id_of(item.get("contentId"))
            if cid not in cids or not budget.worth_reading(item.get("size")):
                continue
            part = await self._make_request(
                "GET", f"/me/messages/{message}/attachments/{_segment(str(item.get('id')))}"
            )
            encoded = part.get("contentBytes")
            if encoded:
                budget.admit(
                    str(cid), str(item.get("contentType") or ""), base64.b64decode(encoded)
                )

    async def download_attachment(
        self,
        message_id: str,
        *,
        attachment_id: str | None = None,
        filename: str | None = None,
        max_bytes: int | None = None,
    ) -> EmailAttachmentContent:
        """Download ONE attachment of a message, by handle or by name.

        Graph lists the attachments of a message (id, name, type, size) and
        serves one ``fileAttachment`` with its ``contentBytes`` (base64) — never
        one the listing already says exceeds ``max_bytes``.

        Args:
            message_id: Graph message id.
            attachment_id: Graph attachment id; wins when given.
            filename: The name as sent, when the id is unknown.
            max_bytes: Refuse, before downloading, a part listed larger.

        Returns:
            The file name, the MIME type as sent and the bytes.

        Raises:
            EmailAttachmentNotFoundError: No attachment matches, or the
                selected one carries no bytes (an item or reference attachment).
            EmailAttachmentAmbiguousError: The name matches several parts.
            EmailAttachmentTooLargeError: The listed size exceeds the bound.
        """
        message = _segment(message_id)
        listing = await self._make_request(
            "GET",
            f"/me/messages/{message}/attachments",
            {"$select": "id,name,contentType,size"},
        )
        listed = [
            {
                "attachmentId": item.get("id", ""),
                "filename": item.get("name", ""),
                "mimeType": item.get("contentType", ""),
                "size": item.get("size", 0),
            }
            for item in listing.get("value", [])
        ]
        chosen = select_attachment(listed, attachment_id=attachment_id, filename=filename)
        ensure_within_bound(chosen, max_bytes=max_bytes)
        part = await self._make_request(
            "GET", f"/me/messages/{message}/attachments/{_segment(chosen['attachmentId'])}"
        )
        encoded = part.get("contentBytes")
        if not encoded:
            raise EmailAttachmentNotFoundError(
                f"attachment {chosen['attachmentId']!r} carries no bytes"
            )
        return EmailAttachmentContent(
            filename=str(part.get("name") or chosen.get("filename") or ""),
            mime_type=str(part.get("contentType") or attachment_mime(chosen)),
            data=base64.b64decode(encoded),
        )

    # =========================================================================
    # WRITE OPERATIONS
    # =========================================================================

    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        is_html: bool = False,
        attachments: Sequence[OutgoingAttachment] = (),
        *,
        single_attempt: bool = True,
    ) -> dict[str, Any]:
        """
        Send a new email via Microsoft Graph.

        Args:
            to: Comma-separated recipient email addresses.
            subject: Email subject.
            body: Email body content.
            cc: Comma-separated CC addresses (optional).
            bcc: Comma-separated BCC addresses (optional).
            is_html: Whether body is HTML (default: False).
            attachments: Files to attach, each carried in the request as a
                ``fileAttachment`` (ADR-321) — ``OUTGOING_FILE_MAX_BYTES`` each.

        Returns:
            Dict with send confirmation.
        """
        message_body: dict[str, Any] = {
            "message": {
                "subject": subject,
                "body": {
                    "contentType": "html" if is_html else "text",
                    "content": body,
                },
                "toRecipients": build_graph_recipients(to),
            }
        }

        if cc:
            message_body["message"]["ccRecipients"] = build_graph_recipients(cc)
        if bcc:
            message_body["message"]["bccRecipients"] = build_graph_recipients(bcc)
        if attachments:
            message_body["message"]["attachments"] = [
                graph_file_attachment(attachment) for attachment in attachments
            ]

        await self._make_request(
            "POST",
            "/me/sendMail",
            json_data=message_body,
            max_retries=1,
        )

        # Counts only at INFO: recipients and subject are the person's content.
        logger.info(
            "outlook_email_sent",
            user_id=str(self.user_id),
            recipients=len(message_body["message"]["toRecipients"]),
        )

        return {"id": "", "labelIds": ["SENT"], "threadId": ""}

    async def get_own_address(self) -> str | None:
        """The connected mailbox's address, from Graph ``/me`` (ADR-314).

        ``mail`` is the mailbox's primary address; a personal account leaves it
        null and signs in with its address as ``userPrincipalName``. A principal
        name that is not an address (a work tenant's internal id) vouches for no
        mailbox.
        """
        me = await self._make_request("GET", "/me", params={"$select": "mail,userPrincipalName"})
        for candidate in (me.get("mail"), me.get("userPrincipalName")):
            if isinstance(candidate, str) and "@" in candidate:
                return candidate
        return None

    async def reply_email(
        self,
        message_id: str,
        body: str,
        reply_all: bool = False,
        is_html: bool = False,
        to: str | None = None,
        cc: str | None = None,
        attachments: Sequence[OutgoingAttachment] = (),
    ) -> dict[str, Any]:
        """
        Reply to an email.

        Args:
            message_id: Message ID to reply to.
            body: Reply body content.
            reply_all: Whether to reply to all recipients.
            is_html: Whether body is HTML.
            to: Override recipient address. If None, replies to original sender.
            cc: The copies chosen instead of Graph's; empty for none.
            attachments: The files it carries.

        Returns:
            Dict with reply confirmation.
        """
        action = "replyAll" if reply_all else "reply"
        reply_body: dict[str, Any] = {}

        # What the person chose instead of what Graph would have done.
        message: dict[str, Any] = {}
        if is_html:
            # A comment takes words: formatted ones are the message's whole body, and Graph
            # refuses the two together, so the original is quoted here by the shared rule.
            original = await self.get_message(message_id)
            content = quoted_reply(
                body,
                str(original.get("body") or ""),
                date=str(original.get("date") or ""),
                sender=str(original.get("from") or ""),
                is_html=True,
            )
            message["body"] = {"contentType": "HTML", "content": content}
        else:
            reply_body["comment"] = body
        if to:
            message["toRecipients"] = build_graph_recipients(to)
        if cc is not None:
            message["ccRecipients"] = build_graph_recipients(cc)
        if attachments:
            message["attachments"] = [graph_file_attachment(item) for item in attachments]
        if message:
            reply_body["message"] = message

        await self._make_request(
            "POST",
            f"/me/messages/{_segment(message_id)}/{action}",
            json_data=reply_body,
            max_retries=1,
        )

        logger.info(
            "outlook_email_replied",
            user_id=str(self.user_id),
            message_id=message_id,
            reply_all=reply_all,
            # Whether, never who: the address is the person's (ADR-317).
            to_override=bool(to),
        )

        return {"id": message_id, "threadId": ""}

    async def forward_email(
        self,
        message_id: str,
        to: str,
        body: str | None = None,
        cc: str | None = None,
        is_html: bool = False,
        include_attachments: bool = True,
        attachments: Sequence[OutgoingAttachment] = (),
    ) -> dict[str, Any]:
        """
        Forward an email.

        Args:
            message_id: Message ID to forward.
            to: Recipient email addresses.
            body: Optional body text to prepend.
            cc: Optional CC addresses.
            is_html: Whether body is HTML.
            include_attachments: Attachments are included automatically by Graph API.
            attachments: The person's own files, after the original's.

        Returns:
            Dict with forward confirmation.
        """
        forward_body: dict[str, Any] = {
            "toRecipients": build_graph_recipients(to),
        }

        # Copies ride on the message: beside ``toRecipients`` Graph answers 202 and drops them.
        message: dict[str, Any] = {}
        if is_html:
            # As for a reply: the whole body, the original set below it by the shared rule.
            original = await self.get_message(message_id)
            content = forwarded_body(
                body,
                str(original.get("body") or ""),
                sender=str(original.get("from") or ""),
                date=str(original.get("date") or ""),
                subject=str(original.get("subject") or ""),
                to=str(original.get("to") or ""),
                is_html=True,
            )
            message["body"] = {"contentType": "HTML", "content": content}
        elif body:
            forward_body["comment"] = body
        if cc:
            message["ccRecipients"] = build_graph_recipients(cc)
        if attachments:
            message["attachments"] = [graph_file_attachment(item) for item in attachments]
        if message:
            forward_body["message"] = message

        await self._make_request(
            "POST",
            f"/me/messages/{_segment(message_id)}/forward",
            json_data=forward_body,
            max_retries=1,
        )

        logger.info(
            "outlook_email_forwarded",
            user_id=str(self.user_id),
            message_id=message_id,
            # A count, never the addresses: they are the person's (ADR-317).
            recipients=len(forward_body["toRecipients"]),
        )

        return {"id": message_id, "threadId": ""}

    async def trash_email(self, message_id: str) -> dict[str, Any]:
        """
        Move an email to the Deleted Items folder.

        Args:
            message_id: Message ID to trash.

        Returns:
            Dict with trash confirmation.
        """
        move_body: dict[str, Any] = {"destinationId": "deleteditems"}

        await self._make_request(
            "POST", f"/me/messages/{_segment(message_id)}/move", json_data=move_body
        )

        logger.info(
            "outlook_email_trashed",
            user_id=str(self.user_id),
            message_id=message_id,
        )

        return {"id": message_id, "labelIds": ["TRASH"], "threadId": ""}

    async def mark_read(self, message_ids: Sequence[str], read: bool) -> dict[str, Any]:
        """Mark messages read or unread, and say which could not be (ADR-369, D2).

        Graph has no batch for ``isRead``: one PATCH per message, a few at a time.
        A message gone since it was listed is named; an authorisation failure
        stops the selection (``mail_moves.settle_each``).

        Args:
            message_ids: The messages (each counted once).
            read: True to mark them read, False unread.

        Returns:
            ``{"updated": [ids], "failed": [{"id", "status"}]}``
            (``mail_read_state``).
        """
        result = await self._patch_each(unique_ids(message_ids), {"isRead": read})
        logger.info(
            "outlook_read_state_changed",
            user_id=str(self.user_id),
            read=read,
            updated=len(result["updated"]),
            failed=len(result["failed"]),
        )
        return result

    # =========================================================================
    # LABELS (FOLDERS)
    # =========================================================================

    async def list_labels(self, use_cache: bool = True) -> dict[str, str]:
        """
        List all mail folders (equivalent to Gmail labels).

        Args:
            use_cache: Whether to use cache (unused, kept for interface compatibility).

        Returns:
            Dict mapping folder ID to display name.
        """
        response = await self._make_request("GET", "/me/mailFolders", {"$top": 100})

        labels: dict[str, str] = {}
        for folder in response.get("value", []):
            normalized = normalize_graph_folder(folder)
            labels[normalized["id"]] = normalized["name"]

        logger.info(
            "outlook_labels_listed",
            user_id=str(self.user_id),
            count=len(labels),
        )

        return labels

    async def system_folder_ids(self) -> frozenset[str]:
        """The ids of the folders a pane never lists as the person's own (ADR-369).

        Graph names a well-known folder in the mailbox's own language (« Boîte
        de réception »), so its display name says nothing of its role; its
        well-known name holds in every locale. A folder the mailbox never created
        (no archive yet) is not among them (:meth:`_well_known_folder_ids`).

        Returns:
            Their Graph ids.
        """
        return frozenset((await self._well_known_folder_ids(GRAPH_SYSTEM_FOLDERS)).values())

    async def resolve_label_names_in_query(self, query: str, use_cache: bool = True) -> str:
        """
        Resolve label/folder names in query string.

        Microsoft Graph handles folder resolution differently from Gmail.
        This method is kept for interface compatibility but performs
        minimal transformation.

        Args:
            query: Query string potentially containing label: operators.
            use_cache: Whether to use cache.

        Returns:
            Query string with resolved label references.
        """
        # Graph routes a folder by endpoint (``graph_mail_query``), never by
        # a ``$filter`` on parentFolderId, which it does not support.
        return query

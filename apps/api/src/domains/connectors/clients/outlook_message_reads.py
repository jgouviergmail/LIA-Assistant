"""One Graph read of a message for every reader of the same moment (ADR-414, parity with Gmail).

Opening a message on the Tools' mail screen asks, at once, the message, its HTML and its ways
out: three requests, each of which read ``/me/messages/{id}`` from Graph again. With the
mailbox's cache, those readers (``shared``) share one read (``message_flight.read_once``)
asking the body and the internet headers with the rest: the HTML reader takes the body when
Graph keeps it as HTML (a body kept as text is still asked for as HTML, apart), the ways out
are read in the headers, and neither changes once a message is received. The message's own
reader is FRESH: it never takes a copy answered before it began. Any other read of a message
is its own, as before, and without a cache each reader reads what it needs. The copies live
under the mailbox's generation, which every write moves (``OutlookCacheGenerationMixin``).
"""

from __future__ import annotations

from typing import Any, Final, Protocol
from uuid import UUID

import structlog

from src.core.constants import REDIS_KEY_OUTLOOK_MESSAGE_PREFIX
from src.core.field_names import FIELD_CACHED_AT
from src.domains.connectors.clients.mail_unsubscribe import Unsubscribe, read_unsubscribe
from src.domains.connectors.clients.message_flight import read_once, refusals_expected
from src.domains.connectors.clients.normalizers.microsoft_email_normalizer import (
    GRAPH_ANSWERED_MARK_EXPAND,
    normalize_graph_message,
)
from src.domains.connectors.clients.path_segments import path_segment
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)

#: Graph answers a body in the format this header asks for (a text body rendered as HTML).
PREFER_HTML_BODY: Final = {"Prefer": 'outlook.body-content-type="html"'}

#: A message whole, its files apart: they are a relationship, expanded or not.
MESSAGE_FIELDS: Final = (
    "id,conversationId,internetMessageId,subject,from,toRecipients,ccRecipients,bccRecipients,"
    "replyTo,body,bodyPreview,receivedDateTime,isRead,isDraft,hasAttachments,"
    "flag,importance,webLink,parentFolderId"
)
MESSAGE_SELECT_FIELDS: Final = f"{MESSAGE_FIELDS},attachments"
#: The list of a message's files, never their bytes.
_ATTACHMENTS_EXPAND: Final = "attachments($select=id,name,contentType,size)"
#: What one read serves the three readers of an opened message: the message, the list of its
#: files, and the internet headers its ways out are read in.
_SHARED_SELECT: Final = f"{MESSAGE_SELECT_FIELDS},internetMessageHeaders"
#: The claims of the reads in flight, in the ``shared_flight`` family (ADR-260).
_MESSAGE_FLIGHT: Final = "outlook_message"


class _ReadsHost(Protocol):
    """What the mixin needs from its client: the request door and the mailbox's cache."""

    user_id: UUID

    async def _mail_cache(self) -> Any: ...

    async def _mail_cache_scope(self, use_cache: bool = True) -> str | None: ...

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        *,
        extra_headers: dict[str, str] | None = None,
        expected_refusals: frozenset[int] = ...,
    ) -> dict[str, Any]: ...


def _path(message_id: str) -> str:
    return (
        f"/me/messages/{path_segment(message_id, connector_type=ConnectorType.MICROSOFT_OUTLOOK)}"
    )


class OutlookMessageReadsMixin:
    """A message, its HTML and its ways out, read once for the readers of the same moment."""

    async def get_message(
        self: _ReadsHost,
        message_id: str,
        format: str = "full",
        fields: list[str] | None = None,
        use_cache: bool = True,
        *,
        mailbox_mark: bool = False,
        shared: bool = False,
        may_be_gone: bool = False,
    ) -> dict[str, Any]:
        """One Outlook message, by its Graph id, always as Graph answers it now.

        Args:
            message_id: Microsoft Graph message ID.
            format: Accepted for parity: Graph answers one form.
            fields: Accepted for parity: the read asks every field a reader uses.
            use_cache: Accepted for parity: an Outlook message is always read fresh, taking
                only a read Graph answered after this one began.
            mailbox_mark: Read with it what the mailbox says it did last with the message
                (« answered », and when: ADR-379). Graph promises ONE relationship expandable
                per request, so this read leaves the files out and is its own.
            shared: One of the routes a screen asks at once (the message, its HTML, its ways
                out): the readers that meet share one read, across workers (ADR-414);
                otherwise the read is the message's alone, as it always was.
            may_be_gone: The caller named this message from an earlier list and handles
                « deleted since »: Graph's 404 is raised, and is no error in the logs
                nor in the metrics.

        Returns:
            The message in the shared vocabulary, with ``from_cache`` (always False: a fresh
            read) and ``cached_at``.

        Raises:
            ConnectorAPIError: Graph refused the read; 404 for a message no longer there.
        """
        expected = refusals_expected(may_be_gone=may_be_gone)
        raw = (
            await _shared(self, message_id, fresh=True, expected_refusals=expected)
            if shared and not mailbox_mark
            else None
        )
        if raw is None:
            raw = await self._make_request(
                "GET",
                _path(message_id),
                (
                    {"$select": MESSAGE_FIELDS, "$expand": GRAPH_ANSWERED_MARK_EXPAND}
                    if mailbox_mark
                    else {"$select": MESSAGE_SELECT_FIELDS, "$expand": _ATTACHMENTS_EXPAND}
                ),
                expected_refusals=expected,
            )
        logger.info("outlook_get_message", user_id=str(self.user_id), message_id=message_id)
        return {
            **normalize_graph_message(raw),
            "from_cache": bool(raw.get("from_cache")),
            FIELD_CACHED_AT: raw.get(FIELD_CACHED_AT),
        }

    async def get_message_html(self: _ReadsHost, message_id: str) -> str | None:
        """The message's HTML body, for display only (ADR-369, D3; ADR-287).

        Graph renders a body stored as text into HTML, so an Outlook message nearly always has
        one. The shared read serves the body Graph keeps as HTML; a body kept as text is asked
        for as HTML, the body alone. A body still answered as text, or an empty one, has none.
        """
        raw = await _shared(self, message_id, fresh=False)
        body = (raw or {}).get("body") or {}
        if str(body.get("contentType") or "").lower() != "html":
            response = await self._make_request(
                "GET", _path(message_id), {"$select": "body"}, extra_headers=PREFER_HTML_BODY
            )
            body = response.get("body") or {}
        content = body.get("content")
        if str(body.get("contentType") or "").lower() != "html" or not isinstance(content, str):
            return None
        return content or None

    async def read_unsubscribe(self: _ReadsHost, message_id: str) -> Unsubscribe | None:
        """The ways out a message names, from its internet headers."""
        raw = await _shared(self, message_id, fresh=False)
        if raw is None:
            raw = await self._make_request(
                "GET", _path(message_id), {"$select": "internetMessageHeaders"}
            )
        headers = {
            str(header.get("name") or "").lower(): str(header.get("value") or "")
            for header in raw.get("internetMessageHeaders") or []
        }
        return read_unsubscribe(
            headers.get("list-unsubscribe"), headers.get("list-unsubscribe-post")
        )


async def _shared(
    host: _ReadsHost,
    message_id: str,
    *,
    fresh: bool,
    expected_refusals: frozenset[int] = frozenset(),
) -> dict[str, Any] | None:
    """The message as Graph answered it for the readers that met; None without a cache."""
    scope = await host._mail_cache_scope()
    if scope is None:
        return None

    async def read() -> dict[str, Any]:
        return await host._make_request(
            "GET",
            _path(message_id),
            {"$select": _SHARED_SELECT, "$expand": _ATTACHMENTS_EXPAND},
            expected_refusals=expected_refusals,
        )

    return await read_once(
        host._mail_cache,
        prefix=REDIS_KEY_OUTLOOK_MESSAGE_PREFIX,
        family=_MESSAGE_FLIGHT,
        item=f"{scope}:{message_id}",
        read=read,
        fresh=fresh,
    )


__all__ = [
    "MESSAGE_FIELDS",
    "MESSAGE_SELECT_FIELDS",
    "PREFER_HTML_BODY",
    "OutlookMessageReadsMixin",
]

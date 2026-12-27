"""One Gmail read of a message for every reader of the same moment (ADR-414).

Opening a message on the Tools' mail screen asks it at once for the message, its HTML and its
ways out: three ``messages.get`` of the same message, landing on any of the workers (measured in
production on 2026-12-09: 42 reads for 16 opens). Those readers say so (``shared=True``) and
share one read (``message_flight.read_once``, the door every provider's shared read goes
through): a FRESH one (``use_cache=False``: the reader's message, whose read and star state must
be the provider's) never takes a copy Gmail answered before it began. Every other reader (a
search's hits, the assistant) reads as before: a kept copy or Gmail, then kept
(``read_kept``), and a fresh one bypasses the cache whole. Without a cache, each reader reads
alone. Out of ``google_gmail_client.py``, frozen at its audited size.
"""

from __future__ import annotations

import asyncio
from typing import Any, Final, Protocol
from uuid import UUID

from src.core.constants import GMAIL_FORMAT_FULL, REDIS_KEY_GMAIL_MESSAGE_PREFIX
from src.domains.connectors.clients.message_flight import read_kept, read_once, refusals_expected
from src.domains.connectors.clients.path_segments import path_segment
from src.domains.connectors.models import ConnectorType

#: The claims of the reads in flight, in the ``shared_flight`` family (ADR-260).
_MESSAGE_FLIGHT: Final = "gmail_message"


class _ReadsHost(Protocol):
    """What the mixin needs from its client."""

    user_id: UUID

    async def _mail_cache(self) -> Any: ...

    async def _mail_cache_scope(self, use_cache: bool = True) -> str | None: ...

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        *,
        expected_refusals: frozenset[int] = ...,
    ) -> dict[str, Any]: ...

    @staticmethod
    def _normalize_message_fields(
        message: dict[str, Any], format: str, *, keep_quoted: bool = False
    ) -> None: ...


class GmailMessageReadsMixin:
    """``messages.get``, read once for the readers of the same moment."""

    async def get_message(
        self: _ReadsHost,
        message_id: str,
        format: str = GMAIL_FORMAT_FULL,
        fields: list[str] | None = None,
        use_cache: bool = True,
        *,
        mailbox_mark: bool = False,
        shared: bool = False,
        may_be_gone: bool = False,
    ) -> dict[str, Any]:
        """One Gmail message, by its id.

        Args:
            message_id: Gmail message id (e.g. ``"17f2a1b2c3d4e5f6"``).
            format: ``minimal``, ``metadata``, ``full`` or ``raw``.
            fields: Accepted for parity; the read asks the whole format.
            use_cache: Take a copy kept or read by another reader; False reads it fresh: alone,
                the cache bypassed whole; shared, taking only a copy Gmail answered after
                this read began.
            mailbox_mark: Accepted for parity (ADR-379): Gmail keeps no « answered »
                mark on a message, so this read is the ordinary one.
            shared: One of the routes a screen asks at once (the message, its HTML, its ways
                out): the readers that meet share one read, across workers (ADR-414).
            may_be_gone: The caller named this message from a list written earlier (a
                history), so « deleted since » is an answer it handles: Gmail's 404 is
                raised, and is no error in the logs nor in the metrics.

        Returns:
            The message (``id``, ``threadId``, ``labelIds``, ``snippet``, ``payload``,
            ``internalDate``, the headers at the top level), with ``from_cache`` — True
            for a copy Gmail answered before this read began — and ``cached_at``.

        Raises:
            ConnectorAPIError: Gmail refused the read; 404 for a message deleted for good.
        """
        # A shared reader asks the cache even fresh: the readers of one screen meet there.
        scope = await self._mail_cache_scope(use_cache or shared)
        expected = refusals_expected(may_be_gone=may_be_gone)
        if scope is None:
            message = await _from_gmail(self, message_id, format, expected)
            return {**message, "from_cache": False}
        item = f"{scope}:{message_id}:{format}"

        async def read() -> dict[str, Any]:
            return await _from_gmail(self, message_id, format, expected)

        if not shared:
            return await read_kept(
                self._mail_cache, prefix=REDIS_KEY_GMAIL_MESSAGE_PREFIX, item=item, read=read
            )
        return await read_once(
            self._mail_cache,
            prefix=REDIS_KEY_GMAIL_MESSAGE_PREFIX,
            family=_MESSAGE_FLIGHT,
            item=item,
            read=read,
            fresh=not use_cache,
        )


async def _from_gmail(
    host: _ReadsHost, message_id: str, format: str, expected_refusals: frozenset[int]
) -> dict[str, Any]:
    """The message as Gmail answers it now, its headers raised to the top level."""
    response = await host._make_request(
        "GET",
        f"/users/me/messages/{path_segment(message_id, connector_type=ConnectorType.GOOGLE_GMAIL)}",
        params={"format": format},
        expected_refusals=expected_refusals,
    )
    # Off the event loop: reading a layout parses it (about 0.1 ms per KB).
    await asyncio.to_thread(host._normalize_message_fields, response, format)
    return response


__all__ = ["GmailMessageReadsMixin"]

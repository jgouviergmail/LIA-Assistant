"""An Outlook mailbox's cache identity and generation, kept at the request door (ADR-414).

Every write through the client's one request door (a message changed, moved, sent, answered or
deleted, a folder made, renamed or deleted) moves the mailbox's GENERATION
(``mail_cache_generation``, one mechanism for every provider): no message kept before a write is
read after it. First in the client's MRO, so its ``_make_request`` wraps the base door every
mixin reaches.
"""

from __future__ import annotations

from typing import ClassVar

from src.domains.connectors.clients.base_microsoft_client import BaseMicrosoftClient
from src.domains.connectors.clients.mail_cache_generation import MailCacheGenerationMixin


class OutlookCacheGenerationMixin(MailCacheGenerationMixin, BaseMicrosoftClient):
    """The mailbox's cache namespace, and the door that ages it on every write."""

    #: Where Graph writes a mailbox: its messages (a reply, a forward and a move included), its
    #: folders, and a message sent whole.
    _MAILBOX_WRITE_PATHS: ClassVar[tuple[str, ...]] = (
        "/me/messages",
        "/me/mailFolders",
        "/me/sendMail",
    )


__all__ = ["OutlookCacheGenerationMixin"]

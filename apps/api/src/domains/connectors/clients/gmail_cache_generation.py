"""A Gmail mailbox's cache identity and generation, kept at the request door (ADR-369).

Out of ``google_gmail_client.py`` (frozen at its audited size): every cached read of a mailbox
lives under the mailbox's GENERATION, and every write through the client's one request door
moves it, whatever came of the write (``mail_cache_generation``, one mechanism for every
provider). First in the client's MRO, so its ``_make_request`` wraps the base door every mixin
reaches.
"""

from __future__ import annotations

from typing import ClassVar

from src.domains.connectors.clients.base_google_client import BaseGoogleClient
from src.domains.connectors.clients.mail_cache_generation import MailCacheGenerationMixin


class GmailCacheGenerationMixin(MailCacheGenerationMixin, BaseGoogleClient):
    """The mailbox's cache namespace, and the door that ages it on every write."""

    #: The mailbox paths whose writes change what a cached read answers (ADR-369) — a label's
    #: deletion or rename changes messages' labelIds and every ``label:`` search.
    _MAILBOX_WRITE_PATHS: ClassVar[tuple[str, ...]] = (
        "/users/me/messages",
        "/users/me/drafts",
        "/users/me/threads",
        "/users/me/labels",
    )


__all__ = ["GmailCacheGenerationMixin"]

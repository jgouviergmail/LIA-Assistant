"""A message's RFC 2822 ``Message-ID`` as a search may carry it (the way back, 2026-11-25).

A mail moved is found again by this header on every provider: a Graph id changes on a move,
an IMAP UID names a message within one folder, a Gmail id never changes. The header is the
SENDER's: only a plain ``<…>`` — no space, no quote, no backslash — ever reaches a query.
"""

from __future__ import annotations

import re
from typing import Final

#: A ``Message-ID`` fit for a quoted search: no space, no double quote, no backslash.
PLAIN_MESSAGE_ID: Final = re.compile(r"<[!#-\[\]-~]+>")


def plain_message_id(value: str | None) -> str | None:
    """The header as a search may carry it.

    Args:
        value: The header as a mailbox handed it over.

    Returns:
        The header trimmed, or None when it is not a plain ``<…>``.
    """
    text = (value or "").strip()
    return text if PLAIN_MESSAGE_ID.fullmatch(text) else None


__all__ = ["PLAIN_MESSAGE_ID", "plain_message_id"]

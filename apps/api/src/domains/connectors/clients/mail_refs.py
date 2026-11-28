"""The ids of the messages a query lists, newest first, read without reading one (2026-11-24).

A reader that only needs to know WHICH messages a folder holds — the inbox analysis reconciling
its rows with the inbox — must not pay a read per message: Gmail's search reads each hit (one
request each), Graph's and IMAP's listings fetch envelopes. Every provider has the cheap half:
Gmail's list call, Graph's listing selecting no word of a message, IMAP's UID SEARCH. The ids
are the ones the client's other doors take (an IMAP id carries its folder and UIDVALIDITY), the
query is translated as the client's search translates it, and a page continues as a search
page does (``list_message_refs`` on ``EmailClientProtocol``).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MessageRefsPage:
    """One page of a listing: the ids, newest first, and the next page's token.

    Attributes:
        ids: The messages' ids, as the client's other doors take them.
        next_page_token: The token of the next page, or None on the last one.
    """

    ids: tuple[str, ...]
    next_page_token: str | None

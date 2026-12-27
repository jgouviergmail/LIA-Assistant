"""What a mail search asks the mailbox, and which side of it (ADR-287).

The chat's mail tool hands every query through :func:`normalize_gmail_query`, in the Gmail
syntax every client translates. It decides the SCOPE a query that names none reads, and
says whether the reading asks for the person's RECEIVED mail alone:

- no query at all, or the inbox asked in words: a LISTING of the inbox — what a person
  calls « my latest e-mails ». The inbox holds the notes the person sent themselves, and
  nothing of it is set aside;
- a needle with no folder (« from:john », « is:unread »): the person's RECEIVED mail,
  archived threads included, drafts excluded. « Received » is the reading's SIDE, never
  ``-in:sent``: Gmail keeps a message the person sent themselves ONCE, labelled ``SENT``
  and ``INBOX``, and the operator dropped it from every search — a message the owner sends
  themself is one they want seen (owner's rule, 2026-12-26). The door
  (``connectors/readable_mail.search_readable_mail``, ``received_by``) passes over what the
  person wrote without receiving it, by the one authorship predicate. An exclusion of sent
  mail a model wrote with no folder (« is:unread -in:sent ») becomes that side as well;
- ``from:me``: what the person sent, never their received side;
- a folder the query names (``in:inbox``, ``label:SENT``, ``in:anywhere``…): read as
  written. Outlook and iCloud set a negated folder aside by folder beside a named one, so an
  exclusion there is left as written.

Trash is excluded unless asked for by its OPERATOR. No date window the person never stated
is added: « my 5 latest e-mails » are the five latest, however old (a 90-day window answered
fewer on a quiet mailbox and said it as all, until 2026-12-26); ``max_results`` bounds the
size. All patterns are English: the planner pivots to English first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from src.core.constants import GMAIL_INBOX_ONLY_KEYWORDS, GMAIL_TRASH_KEYWORDS

#: Whole queries a model writes instead of an operator, and the operator they mean.
_LLM_ERROR_NORMALIZATIONS: Final[dict[str, str]] = {
    # A whole-query "inbox" or "received" is a LISTING of the inbox — what a
    # person calls their mail (ADR-287; it used to become "everything but
    # sent", archived threads included).
    "inbox": "label:inbox",
    "received": "label:inbox",
    "sent": "in:sent",
    # A whole-query "trash"/"deleted" is the natural-language ask for the trash
    # folder; map it to the operator (same pattern as "sent"). Matching these as
    # bare substrings instead would pull trashed mail into unrelated searches
    # such as "deleted invoices" — see GMAIL_TRASH_KEYWORDS.
    "trash": "in:trash",
    "deleted": "in:trash",
}

#: A folder the query names: an ``in:`` or ``label:`` operator that is not negated, a group's
#: brace or parenthesis included (Gmail groups terms so).
_NAMED_FOLDER: Final = re.compile(r"(?:^|[\s({])(?:in|label):\S", re.IGNORECASE)
#: An exclusion of the Sent folder, with the space before it.
_SENT_EXCLUSION: Final = re.compile(r"(?:^|\s)-(?:in|label):sent(?=\s|$)", re.IGNORECASE)
#: The person named as the sender (Gmail's own word for them).
_OWN_SENDER: Final = re.compile(r"(?:^|\s)from:me(?=\s|$)", re.IGNORECASE)
#: What a search excludes unless the query names it.
_DRAFTS_EXCLUDED: Final = "-in:draft"
_TRASH_EXCLUDED: Final = "-in:trash"


@dataclass(frozen=True, slots=True)
class NormalizedMailQuery:
    """A search as the mailbox reads it, and the side of the mailbox it asks for.

    Attributes:
        text: The query every client translates.
        received_only: Whether the search asks for the person's RECEIVED mail alone: the
            door then passes over what they wrote without receiving it, their notes to
            themselves kept.
    """

    text: str
    received_only: bool


def normalize_gmail_query(query: str) -> NormalizedMailQuery:
    """Read a model's query as the mailbox will, and say which side of it it asks for.

    Args:
        query: The query as the planner or the loop wrote it.

    Returns:
        The query to send, and whether it asks for the person's received mail alone.
    """
    # Strip enclosing quotes (a model sometimes adds them).
    if query.startswith('"') and query.endswith('"') and query.count('"') == 2:
        query = query[1:-1]
    query = _LLM_ERROR_NORMALIZATIONS.get(query.strip().lower(), query)
    lowered = query.lower()
    received_only = False
    if not _NAMED_FOLDER.search(query):
        if not query.strip() or any(keyword in lowered for keyword in GMAIL_INBOX_ONLY_KEYWORDS):
            query = f"{query} label:inbox".strip()
        else:
            received_only = not _OWN_SENDER.search(query)
            if received_only:
                query = _SENT_EXCLUSION.sub("", query).strip()
            if _DRAFTS_EXCLUDED not in query.lower():
                query = f"{query} {_DRAFTS_EXCLUDED}".strip()
    if not any(keyword in lowered for keyword in GMAIL_TRASH_KEYWORDS) and (
        _TRASH_EXCLUDED not in query.lower()
    ):
        query = f"{query} {_TRASH_EXCLUDED}".strip()
    return NormalizedMailQuery(text=query, received_only=received_only)


__all__ = ["NormalizedMailQuery", "normalize_gmail_query"]

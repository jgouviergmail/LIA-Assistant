"""The SMS recipient field's suggestions: mobile lines only (spec 2026-11-18, § 5.6).

While the person types a recipient, the contacts of their contacts connector are offered by
name, first name or digits — one line per number that can receive an SMS — through the same
book reading and the same match as « Send by e-mail » (``email_share/recipients``,
``email_share/recipient_match``), with this field's own projection, memo and read counter.

A query that is itself a number is read too: its E.164 line, or what it reads as when it
cannot receive an SMS, so the chip shows the normalised number before anything is sent. The
classification stays on the server: no phone library ships to the browser.

No model, no spend, no register row: the person's own hand (owner decision 2026-10-30).
"""

from __future__ import annotations

import asyncio
from uuid import UUID

from src.core.constants import (
    EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
    EMAIL_SHARE_RECIPIENT_SUGGESTIONS_MAX,
)
from src.domains.email_share.recipient_match import (
    LineEntry,
    is_searchable,
    match_lines,
    project_mobile_lines,
    reads_as_number,
)
from src.domains.email_share.recipients import DirectoryMemo, projected_directory
from src.domains.sms.sending_schemas import (
    SmsRecipientSuggestion,
    SmsRecipientSuggestions,
    SmsTypedLine,
)
from src.domains.telephony.phone_numbers import deployment_region, mobile_line, read_line
from src.infrastructure.observability.metrics_sms_sending import (
    sms_recipient_directory_reads_total,
)

#: The mobile lines this worker projected, per account and book version.
_LINES = DirectoryMemo[LineEntry]()


def typed_line(query: str) -> SmsTypedLine | None:
    """What a typed number reads as, or None when the query is not a number."""
    if not reads_as_number(query):
        return None
    return SmsTypedLine(
        line=mobile_line(query), kind=read_line(query).kind, region=deployment_region()
    )


async def suggest_lines(user_id: UUID, query: str) -> SmsRecipientSuggestions:
    """The lines to offer for what is being typed, and the typed number read.

    Never raises: a book that cannot be read offers nothing, and the field stays a field
    for a typed number.

    Args:
        user_id: The account.
        query: One recipient being typed (a name, a first name, digits).

    Returns:
        The suggestions, possibly empty, and the query read as a number when it is one.
    """
    typed = typed_line(query)
    if not is_searchable(query, EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS):
        return SmsRecipientSuggestions(query=query, suggestions=[], typed=typed)
    book = await projected_directory(
        user_id,
        _LINES,
        project_mobile_lines,
        reads=sms_recipient_directory_reads_total,
        recorded=False,
    )
    if book is None:
        return SmsRecipientSuggestions(query=query, suggestions=[], typed=typed)
    entries, truncated = book
    found = await asyncio.to_thread(
        match_lines,
        entries,
        query,
        limit=EMAIL_SHARE_RECIPIENT_SUGGESTIONS_MAX,
        min_chars=EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
    )
    return SmsRecipientSuggestions(
        query=query,
        suggestions=[SmsRecipientSuggestion(name=item.name, line=item.line) for item in found],
        typed=typed,
        truncated=truncated,
    )

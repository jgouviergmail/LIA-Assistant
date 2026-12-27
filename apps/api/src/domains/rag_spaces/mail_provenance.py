"""Which message of an indexed mail thread a passage belongs to (ADR-262 amendment 2026-12-21).

A followed Gmail thread is indexed as ONE Markdown document (``mail_render.py``): a title,
then one section per message, each opened by a header line of a strict form,
``## <ISO 8601 instant to the minute with its offset> <sender>``, then cut into
overlapping passages. A passage's date and sender are those of the header governing its
FIRST character: its own when it opens on one, else the last header before it — which a
passage overlapping its predecessor may carry too, so a header whose line the passage
itself holds lies AFTER its first character and is passed over.

Derived at reading, from the stored passages alone: nothing is written, and every mail
passage already indexed is labelled at once. Recognised by the strict form only: a
Markdown heading in a body (« ## Agenda ») is no header; a body line imitating the form
is read as one, with the trust of the passage that carries it. Two limits, stated: a
message Gmail would not date has no instant to state (the renderer sorts it first, so
it governs nothing that follows); two messages of one sender in the same minute write
the same header line, and a passage holding the later one may be told the earlier one.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

# The line `mail_render._render_message` writes: `## {instant} {sender}`.strip(), the
# instant `isoformat(timespec="minutes")` of an aware datetime (offset always present).
_HEADER = re.compile(r"^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}[+-]\d{2}:\d{2})(?: (.+))?$", re.MULTILINE)
#: The same header's opening, as PostgreSQL's `~` reads it: what selects the passages
#: that may carry one (a superset of `_HEADER`, which then decides).
HEADER_OPENING_SQL = r"(^|\n)## [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}"


@dataclass(frozen=True, slots=True)
class MailProvenance:
    """The message a passage of a mail thread belongs to.

    Attributes:
        sent_at: When the message was sent, aware, in UTC, to the minute.
        sender: Its sender as the thread names it, or None when it names none.
    """

    sent_at: datetime
    sender: str | None


def _headers(text: str) -> list[tuple[int, str, MailProvenance]]:
    """The headers a text holds, in order: position, line, provenance.

    A line of the form whose instant no calendar holds (a 13th month, a 99-hour
    offset, the first hours of the year 1 east of Greenwich) is text, never a header
    and never an error: a third party's words cannot break a search.
    """
    found: list[tuple[int, str, MailProvenance]] = []
    for match in _HEADER.finditer(text):
        try:
            sent_at = datetime.fromisoformat(match.group(1)).astimezone(UTC)
        except ValueError, OverflowError:
            continue
        sender = (match.group(2) or "").strip() or None
        found.append((match.start(), match.group(0), MailProvenance(sent_at, sender)))
    return found


def governing_header(passage: str, earlier: Sequence[str]) -> MailProvenance | None:
    """Return the provenance of a passage's first character.

    Args:
        passage: The passage's text.
        earlier: The document's earlier passages that may carry a header, in document
            order (the closest last); passages carrying none may be included.

    Returns:
        The governing header's provenance: the passage's own when it opens on a
        header; else the last header of the earlier passages whose line the passage
        does not hold; else, for an opening passage (a title, then the first
        message), its first header; else None.
    """
    own = _headers(passage)
    if own and own[0][0] == 0:
        return own[0][2]
    for previous in reversed(earlier):
        for _, line, provenance in reversed(_headers(previous)):
            if line not in passage:
                return provenance
    return own[0][2] if own else None

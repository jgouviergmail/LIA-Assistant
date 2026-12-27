"""A Gmail-style mail query as ONE request Microsoft Graph accepts (RC3.1).

Graph serves a mail listing under three documented constraints, none of which
a Gmail query knows about:

* on ``/messages`` a ``$search`` (KQL) combines with neither ``$filter`` nor
  ``$orderby`` — its results come newest SENT first;
* a ``$filter`` with ``$orderby`` is accepted only when the sort property LEADS
  the filter — absent, or after another property, Graph answers
  ``InefficientFilter``;
* KQL documents ``from``/``to``/``cc``/``subject``, words and
  ``hasAttachments:true``, a ``received`` date only as a single day (no range
  is documented), and no read state at all.

The translation used to produce a search AND a filter and let the client drop
the SEARCH — the very criterion naming the mail — so « Marie's unread mails »
listed every unread mail, and a filter alone was refused for its order. It now
decides ONE request:

* nothing to search → a ``$filter`` led by the sort property;
* only a sender's exact address to search, beside another condition → the same
  ``$filter`` (``from/emailAddress/address eq`` is documented), so the sender,
  the dates and the read state are all the server's;
* otherwise → a ``$search`` carrying every term KQL documents.

What the request cannot carry — beside a search, a date or a read state; and
the star (Outlook's flag), which neither form is documented to carry — is
checked on each message of the page it returns. That page may hold fewer
messages than asked while more match further on: the caller is told how many
were set aside (:meth:`GraphMailQuery.screen`), never left to read a thin page
as the whole answer.

A NEGATED operator holds too (it used to be stripped: « not the newsletter »
listed the newsletter): a state or a date is its opposite clause, a person or a
subject is set aside on the page — KQL documents no ``NOT`` —, and a folder is
excluded by reading another one. Excluding the very folder the request reads is
said (:attr:`GraphMailQuery.excludes_its_folder`), never served as its opposite.

A date is always the SORT property's: a drafts listing sorts and filters on a
draft's last save, the mail on its reception.

A folder the query names is routed by endpoint: a well-known one by its Graph
id, a folder of the person's own by its NAME, which the client resolves among
the mailbox's folders (``mail_folders``) — never the inbox in its place.

Gmail's ``in:anywhere`` is no folder: it reads every folder of the mailbox
(``/me/messages``, Deleted Items included). It used to be read as a folder of
the person's own named « anywhere », and the search answered NOT_FOUND
(measured 2026-12-06). KQL documents no folder and a ``$search`` combines with
no ``$filter``, so a folder the query excludes is then set aside on each page by
the ``parentFolderId`` every message carries (:meth:`GraphMailQuery.outside`,
its ids resolved by the client), as any condition the request cannot carry.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Final

from src.core.validators import validate_email
from src.domains.connectors.clients.mail_folders import MAIL_QUERY_DATE_FORMAT_ERROR

RECEIVED: Final = "receivedDateTime"

#: Every message postdates it: a filter naming no date is led by the sort
#: property through it (the documented InefficientFilter rules).
_EARLIEST: Final = "1900-01-01T00:00:00Z"
#: What orders a listing on its sort property, the newest first.
_NEWEST_FIRST: Final = " desc"

#: An operator, negated by a leading ``-`` — never a hyphen inside a word
#: (``reply-to:`` is a term, not a negated ``to:``).
_OPERATOR: Final = re.compile(
    r'(?<![\w-])(-?)(from|to|cc|subject|after|before|label|is|has|in):("(?:[^"\\]|\\.)*"|\S+)'
)
_PEOPLE_AND_SUBJECT: Final = frozenset({"from", "to", "cc", "subject"})
#: Where a people operator reads a Graph message.
_PEOPLE_FIELDS: Final[dict[str, str]] = {
    "from": "from",
    "to": "toRecipients",
    "cc": "ccRecipients",
}
#: A negated state is its opposite.
_OPPOSITES: Final[dict[tuple[str, str], tuple[str, str]]] = {
    ("is", "read"): ("is", "unread"),
    ("is", "unread"): ("is", "read"),
}
_DATE_FORMATS: Final = ("%Y/%m/%d", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S")

#: The Sent folder's Graph id: every message it lists is one the person sent (ADR-412).
GRAPH_SENT_FOLDER: Final = "sentitems"

#: Well-known folder names (the ``label:`` / ``in:`` values) → Graph folder ids.
_FOLDERS: Final[dict[str, str]] = {
    "inbox": "inbox",
    "sent": GRAPH_SENT_FOLDER,
    "sentitems": GRAPH_SENT_FOLDER,
    "sent messages": GRAPH_SENT_FOLDER,
    "drafts": "drafts",
    "draft": "drafts",
    "trash": "deleteditems",
    "deleted items": "deleteditems",
    "deleteditems": "deleteditems",
    "junk": "junkemail",
    "spam": "junkemail",
    "junkemail": "junkemail",
    "archive": "archive",
}
#: The ``in:`` value Gmail reads as every folder of the mailbox.
_ANYWHERE: Final = "anywhere"

type _Check = Callable[[Mapping[str, Any]], bool]


@dataclass(frozen=True, slots=True)
class _Condition:
    """One condition of a query: how a page checks it, and how Graph may carry it."""

    holds: _Check
    #: Its ``$filter`` clause, when Graph documents one.
    odata: str | None = None
    #: Its KQL term, when ``$search`` documents one.
    kql: str | None = None
    #: Whether a ``$filter`` must put it first (a date on the sort property).
    leads: bool = False


@dataclass(frozen=True, slots=True)
class GraphMailQuery:
    """One Graph request for a Gmail-style query, and what its pages still owe it.

    Attributes:
        folder: The well-known folder the request routes to; None when it reads
            every folder of the mailbox (``in:anywhere``).
        params: ``{"$search": …}``, or ``{"$filter": …, "$orderby": …}``, or
            ``{"$orderby": …}`` alone.
        folder_name: A folder of the person's own the query names, which the
            client must resolve; None when the folder is well-known.
        excludes_its_folder: Whether a negated ``in:``/``label:`` names the
            very folder the request reads — a question one folder cannot serve.
        excluded_folders: The values its negated ``in:``/``label:`` name, as
            written: reading one folder excludes them all, reading every folder
            sets their messages aside (:meth:`outside`).
        sent_folder_id: The Sent folder's id, which the client resolves when the
            request reads every folder; None when nobody asked for it.
    """

    folder: str | None
    params: Mapping[str, str]
    folder_name: str | None = None
    excludes_its_folder: bool = False
    excluded_folders: tuple[str, ...] = ()
    sent_folder_id: str | None = None
    _unsent: tuple[_Condition, ...] = field(default=(), repr=False)

    @property
    def sorted_on(self) -> str | None:
        """The date the listing sorts on, newest first; None for a ``$search``, which takes none."""
        return self.params.get("$orderby", "").removesuffix(_NEWEST_FIRST) or None

    def before(self, instant: datetime) -> GraphMailQuery:
        """This listing, narrowed to the messages whose sort date precedes an instant.

        The bound LEADS the filter: Graph refuses it anywhere else (``InefficientFilter``).

        Args:
            instant: The bound, of which whole seconds are read.

        Returns:
            The same query, bounded.
        """
        bound = f"{self.sorted_on} lt {graph_stamp(instant)}"
        held = self.params.get("$filter")
        bounded = f"{bound} and {held}" if held else bound
        return replace(self, params={**self.params, "$filter": bounded})

    @property
    def reads_whole_mailbox(self) -> bool:
        """Whether the request reads every folder (``/me/messages``): Gmail's ``in:anywhere``."""
        return self.folder is None

    @property
    def reads_sent_folder(self) -> bool:
        """Whether the request reads the Sent folder alone: each hit is one the person sent."""
        return self.folder == GRAPH_SENT_FOLDER and self.folder_name is None

    def was_sent(self, message: Mapping[str, Any]) -> bool:
        """Whether the folder a hit sits in says the person sent it (ADR-412).

        Graph writes no such word on a message, and two folders can vouch for it: the
        Sent folder read alone, or the one every hit of a wider reading names.

        Args:
            message: A hit, as Graph returned it.

        Returns:
            True for a message of the Sent folder; any other folder says nothing.
        """
        if self.reads_sent_folder:
            return True
        folder_id = message.get("parentFolderId")
        return self.sent_folder_id is not None and folder_id == self.sent_folder_id

    def outside(self, folder_ids: Collection[str]) -> GraphMailQuery:
        """This query, the messages of ``folder_ids`` set aside on each of its pages.

        Args:
            folder_ids: The Graph ids of the folders the query excludes.

        Returns:
            The same query when there is nothing to set aside, else one whose page
            checks also read each message's ``parentFolderId``.
        """
        if not folder_ids:
            return self
        ids = frozenset(folder_ids)
        aside = _Condition(lambda message: message.get("parentFolderId") not in ids)
        return replace(self, _unsent=(*self._unsent, aside))

    def screen[M: Mapping[str, Any]](self, messages: Sequence[M]) -> tuple[list[M], int]:
        """The page's messages that meet what the request could not carry.

        Args:
            messages: A page of Graph messages, as the request returned them.

        Returns:
            The messages kept, in order, and how many were set aside.
        """
        kept = [m for m in messages if all(c.holds(m) for c in self._unsent)]
        return kept, len(messages) - len(kept)


@dataclass(slots=True)
class _Parsed:
    """What a query names, operator by operator."""

    terms: list[str] = field(default_factory=list)
    conditions: list[_Condition] = field(default_factory=list)
    folder: str | None = "inbox"
    folder_name: str | None = None
    excluded: list[str] = field(default_factory=list)

    @property
    def excludes_its_folder(self) -> bool:
        """Whether an excluded folder is the one the request reads (never every folder)."""
        folder = self.folder
        if folder is None:
            return False
        return any(_routes_to(value, folder, self.folder_name) for value in self.excluded)


def graph_mail_query(text: str, *, sort_property: str = RECEIVED) -> GraphMailQuery:
    """Translate a Gmail-style query into one Graph request.

    Args:
        text: The query (``from:``, ``to:``, ``cc:``, ``subject:``, ``after:``,
            ``before:``, ``is:read``/``is:unread``/``is:starred``,
            ``has:attachment``, ``label:``/``in:`` — ``in:anywhere`` for every
            folder —, each negated by a leading ``-``, and words).
        sort_property: The date the listing sorts on, newest first — and the
            one its date conditions read.

    Returns:
        The request's folder and parameters, and the page checks it leaves.

    Raises:
        ValueError: A date operator whose value is not a date.
    """
    parsed = _parse(text.strip(), sort_property)
    terms, conditions = parsed.terms, parsed.conditions
    order = f"{sort_property}{_NEWEST_FIRST}"
    sender = _sole_sender(terms)
    if sender is not None and conditions:
        address = sender.replace("'", "''")
        conditions.append(
            _Condition(lambda _: True, odata=f"from/emailAddress/address eq '{address}'")
        )
        terms = []
    if not terms:
        unsent = tuple(c for c in conditions if c.odata is None)
        params = _filtered([c for c in conditions if c.odata], sort_property, order)
    else:
        kql = [*terms, *(c.kql for c in conditions if c.kql)]
        unsent = tuple(c for c in conditions if c.kql is None)
        params = {"$search": f'"{" ".join(kql)}"'}
    return GraphMailQuery(
        folder=parsed.folder,
        params=params,
        folder_name=parsed.folder_name,
        excludes_its_folder=parsed.excludes_its_folder,
        excluded_folders=tuple(parsed.excluded),
        _unsent=unsent,
    )


def _parse(text: str, sort_property: str) -> _Parsed:
    """The KQL terms, the conditions and the folders a query names."""
    parsed = _Parsed()
    last_end = 0
    for match in _OPERATOR.finditer(text):
        if words := text[last_end : match.start()].strip():
            parsed.terms.append(words)
        last_end = match.end()
        negated, operator, value = match.group(1) == "-", match.group(2), match.group(3)
        value = value.strip('"')
        if negated:
            _negate(parsed, operator, value, sort_property)
        elif operator in _PEOPLE_AND_SUBJECT:
            parsed.terms.append(f"{operator}:{value}")
        elif condition := _condition(operator, value, sort_property):
            parsed.conditions.append(condition)
        elif operator in ("label", "in"):
            parsed.folder, parsed.folder_name = _scope(value)
    if words := text[last_end:].strip():
        parsed.terms.append(words)
    return parsed


def _scope(value: str) -> tuple[str | None, str | None]:
    """Where a ``label:`` / ``in:`` value reads: every folder, a well-known one, or a name.

    Returns:
        The well-known folder (None for every folder), and the name of a folder of the
        person's own the client resolves (None otherwise).
    """
    if value.lower() == _ANYWHERE:
        return None, None
    well_known = well_known_folder(value)
    return (well_known, None) if well_known else ("inbox", value)


def well_known_folder(value: str) -> str | None:
    """The Graph well-known name a ``label:`` / ``in:`` value designates, else None.

    Args:
        value: The value as written (``trash``, ``Spam``, ``sent messages``…).

    Returns:
        Its well-known name (``deleteditems``, ``junkemail``…); None for a folder of
        the person's own.
    """
    return _FOLDERS.get(value.lower())


def _negate(parsed: _Parsed, operator: str, value: str, sort_property: str) -> None:
    """What a negated operator states: a condition, or a folder the read excludes."""
    if operator in ("label", "in") and value.lower() != "starred":
        parsed.excluded.append(value)
    elif condition := _negation(operator, value, sort_property):
        parsed.conditions.append(condition)


def _condition(operator: str, value: str, sort_property: str) -> _Condition | None:
    """The condition a date, state or attachment operator states, if any."""
    if operator in ("after", "before"):
        bound = _bound(value)
        if operator == "after":
            return _Condition(
                _dated(sort_property, lambda instant: instant >= bound),
                odata=f"{sort_property} ge {graph_stamp(bound)}",
                leads=True,
            )
        return _Condition(
            _dated(sort_property, lambda instant: instant < bound),
            odata=f"{sort_property} lt {graph_stamp(bound)}",
            leads=True,
        )
    state = value.lower()
    if operator == "is" and state in ("read", "unread"):
        wanted = state == "read"
        return _Condition(
            lambda m: m.get("isRead") is wanted, odata=f"isRead eq {str(wanted).lower()}"
        )
    if (operator, state) in (("is", "starred"), ("label", "starred")):
        return _Condition(_flagged)
    if operator == "has" and state == "attachment":
        return _Condition(lambda _: True, odata="hasAttachments eq true", kql="hasAttachments:true")
    return None


def _negation(operator: str, value: str, sort_property: str) -> _Condition | None:
    """The condition a negated operator states, when its positive form has one."""
    if operator in ("after", "before"):
        return _condition("before" if operator == "after" else "after", value, sort_property)
    state = value.lower()
    if (operator, state) in _OPPOSITES:
        opposite, opposite_state = _OPPOSITES[(operator, state)]
        return _condition(opposite, opposite_state, sort_property)
    if (operator, state) in (("is", "starred"), ("label", "starred")):
        return _Condition(lambda m: not _flagged(m))
    if operator == "has" and state == "attachment":
        return _Condition(
            lambda m: m.get("hasAttachments") is False, odata="hasAttachments eq false"
        )
    if operator in _PEOPLE_AND_SUBJECT:
        return _Condition(_lacks(operator, value))
    return None


def _routes_to(value: str, folder: str, folder_name: str | None) -> bool:
    """Whether a ``label:`` / ``in:`` value names the folder the request reads."""
    if folder_name is not None:
        return value.casefold() == folder_name.casefold()
    return _FOLDERS.get(value.lower()) == folder


def _filtered(conditions: Sequence[_Condition], sort_property: str, order: str) -> dict[str, str]:
    """A ``$filter`` led by the sort property, or the sorted listing alone."""
    if not conditions:
        return {"$orderby": order}
    leading = [str(c.odata) for c in conditions if c.leads] or [f"{sort_property} ge {_EARLIEST}"]
    following = [str(c.odata) for c in conditions if not c.leads]
    return {"$filter": " and ".join([*leading, *following]), "$orderby": order}


def _sole_sender(terms: Sequence[str]) -> str | None:
    """The address a query searches for alone (``from:`` an exact address), else None."""
    if len(terms) != 1 or not terms[0].startswith("from:"):
        return None
    address = terms[0].removeprefix("from:")
    return address if validate_email(address) else None


def _bound(value: str) -> datetime:
    """The instant a date operator names: a day's UTC midnight, or Unix seconds.

    Raises:
        ValueError: The value is neither.
    """
    text = value.strip("'\"")
    if text.isdigit() and len(text) > len("YYYYMMDD"):
        # datetime's supported Unix range fits in twelve decimal digits.
        # Bound before integer conversion and normalize OS-specific failures.
        if not text.isascii() or len(text) > 12:
            raise ValueError(MAIL_QUERY_DATE_FORMAT_ERROR)
        try:
            return datetime.fromtimestamp(int(text), UTC)
        except ValueError, OverflowError, OSError:
            raise ValueError(MAIL_QUERY_DATE_FORMAT_ERROR) from None
    for date_format in _DATE_FORMATS:
        try:
            day = datetime.strptime(text, date_format)
        except ValueError:
            continue
        return datetime(day.year, day.month, day.day, tzinfo=UTC)
    try:
        day = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(MAIL_QUERY_DATE_FORMAT_ERROR) from None
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _dated(sort_property: str, accepts: Callable[[datetime], bool]) -> _Check:
    """A page check on a message's ``sort_property`` date; an unreadable one never matches."""

    def holds(message: Mapping[str, Any]) -> bool:
        instant = graph_instant(message.get(sort_property))
        return instant is not None and accepts(instant)

    return holds


def _lacks(operator: str, value: str) -> _Check:
    """A page check: the message does not show ``value`` where ``operator`` reads."""
    needle = value.casefold()

    def holds(message: Mapping[str, Any]) -> bool:
        return needle not in _shown(message, operator)

    return holds


def _shown(message: Mapping[str, Any], operator: str) -> str:
    """What a people or subject operator reads on a Graph message, folded."""
    if operator == "subject":
        return str(message.get("subject") or "").casefold()
    people = message.get(_PEOPLE_FIELDS[operator])
    entries = people if isinstance(people, list) else [people]
    addresses = [
        entry["emailAddress"]
        for entry in entries
        if isinstance(entry, Mapping) and isinstance(entry.get("emailAddress"), Mapping)
    ]
    return " ".join(
        f"{address.get('name') or ''} {address.get('address') or ''}" for address in addresses
    ).casefold()


def _flagged(message: Mapping[str, Any]) -> bool:
    """Whether a Graph message carries Outlook's flag — Gmail's star."""
    flag = message.get("flag")
    return isinstance(flag, Mapping) and flag.get("flagStatus") == "flagged"


def graph_instant(value: Any) -> datetime | None:
    """A Graph timestamp, aware; None when absent or unreadable."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def graph_stamp(instant: datetime) -> str:
    """An aware instant as a ``$filter`` writes it: in UTC, to the second."""
    return f"{instant.astimezone(UTC).replace(tzinfo=None).isoformat(timespec='seconds')}Z"


__all__ = [
    "RECEIVED",
    "GraphMailQuery",
    "graph_instant",
    "graph_mail_query",
    "graph_stamp",
    "well_known_folder",
]

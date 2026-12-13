"""What an act carries of the person (ADR-059 amendment (k)).

The browser agent acts alone until an act commits the person, and an act commits them only
through what it carries of them:

- a way to reach them or to name them: an e-mail address, recognised by its shape; a phone
  number, by the numbering plans of the regions it may come from; their own whole name; a
  field that declares it takes one (``type=email``, ``type=tel``, the ``autocomplete`` names
  of the HTML standard);
- their account on the site: the context holds their sign-in there — a kept one was loaded,
  they drove the page themselves, a contact of theirs was sent there, or the address came
  from one of their own records — and the request is no read by HTTP's own contract.

Nothing else is read: no word of any language, no shape of a form. A posted search for a
date carries nothing of anyone and passes; an e-mail address typed in a plain text field is
an address. Measured on 173 forms of real public pages (2026-12-09): no consultation held,
46 submissions in 51 caught, the five others anonymous — a vote, a page rating, a public
archive. That is the written limit: an act that carries nothing of the person, sent under
no account, is not theirs to confirm.

This module holds the rules and what ONE browser context carries (:class:`ContextStakes`);
``commitments.py`` reads a form before the act, ``post_net.py`` judges a request on the wire.
"""

from __future__ import annotations

import email
import ipaddress
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any, Literal
from urllib.parse import parse_qsl, unquote_plus, urlsplit

import structlog

from src.core.constants import (
    BROWSER_ACCOUNT_MARK_EVERYWHERE,
    BROWSER_ACCOUNT_MARK_MAX_CHARS,
    BROWSER_PHONE_READ_CHARS,
    BROWSER_SENT_BODY_READ_BYTES,
    BROWSER_TYPED_CONTACT_MIN_CHARS,
    BROWSER_TYPED_CONTACTS_KEPT,
)
from src.domains.shared.text_normalization import fold_name

logger = structlog.get_logger(__name__)

#: Why an act waits for the person: it carries a way to reach them, or acts under their account.
Stake = Literal["contact", "account"]

#: The methods HTTP defines as safe (RFC 9110 §9.2.1): a request that only reads.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

#: An e-mail address by its shape: a local part, ``@``, a domain whose last label is letters.
#: ``frontend@2.4.1`` is a version, ``a@b`` reaches nobody. Anchored on the ``@`` and every
#: label bounded (a domain's are 63 characters at most), so a long value is read in one pass.
_LOCAL_CHAR = r"[^\s@<>()\[\],;:\"'/\\]"
_LABEL = r"[^\s@<>()\[\],;:\"'/\\.]{1,63}"
_EMAIL = re.compile(
    rf"(?<={_LOCAL_CHAR})@(?:{_LABEL}\.)+(?:xn--[a-z0-9-]{{2,59}}|[^\W\d_]{{2,63}})",
    re.IGNORECASE,
)
#: A name's words, folded: letters of any alphabet, nothing else.
_WORDS = re.compile(r"[^\W\d_]+")

#: What the HTML standard lets a field declare it takes (``autocomplete``), kept to what
#: reaches or names a person. A postcode, a town, a country and a birth date name nobody
#: (measured: a council lookup declares ``postal-code``, an age gate asks a birth date).
_IDENTIFYING_TYPES = frozenset({"email", "tel"})
_IDENTIFYING_TOKENS = frozenset(
    {
        "name",
        "given-name",
        "additional-name",
        "family-name",
        "nickname",
        "username",
        "email",
        "impp",
        "tel",
        "street-address",
    }
)
_IDENTIFYING_PREFIXES = ("tel-", "address-line")

#: A payment card's number where a value may hold one: fifteen or sixteen digits, alone.
_CARD_CANDIDATE = re.compile(r"(?<![0-9A-Za-z])\d(?:[ -]?\d){14,15}(?![0-9A-Za-z])")
#: The one network whose numbers take fifteen digits.
_FIFTEEN_DIGIT_PREFIXES = ("34", "37")

#: Second levels under which a country's registrable domains take three labels.
_GENERIC_SECOND_LEVELS = frozenset(
    {"ac", "co", "com", "edu", "go", "gob", "gouv", "gov", "mil", "ne", "net", "nic", "or", "org"}
)
#: The one country whose domain is not its region's code.
_TLD_REGIONS = {"uk": "GB"}

#: The GraphQL operations that change something, or keep a channel open.
_GRAPHQL_WRITES = frozenset({"mutation", "subscription"})
_GRAPHQL_OPERATIONS = _GRAPHQL_WRITES | {"query"}
#: What a document defines at its top level: an operation, or a fragment they share.
_GRAPHQL_DEFINITIONS = _GRAPHQL_OPERATIONS | {"fragment"}
_GRAPHQL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

#: A request the Beacon API or a link's ``ping`` sends: its answer reaches no page, so no act
#: of a page waits on it.
_ANSWERLESS = "ping"


@dataclass(frozen=True, slots=True)
class Owner:
    """What the account states of the person, as the rules read it.

    Attributes:
        names: The names the person gave. A name of one word identifies nobody here.
        regions: The regions a phone number written the national way is read in: the
            person's own (their declared number's, their clock's).
    """

    names: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()


def reads_by_contract(method: str) -> bool:
    """Whether a request only reads, by HTTP's own contract.

    Args:
        method: The request's method, any case.

    Returns:
        True for the safe methods; POST says nothing either way.
    """
    return method.upper() in SAFE_METHODS


def site_of(url: str) -> str:
    """The registrable domain of an address, read from its host.

    Its last two labels, three under a generic second level of a country (``co.uk``,
    ``gouv.fr``). Where the public suffix list knows better (two tenants of one hosting
    domain), the rule holds MORE, never less.

    Args:
        url: An absolute address.

    Returns:
        Its site; an IP address is its own site; empty for an address with no host.
    """
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _GENERIC_SECOND_LEVELS:
            return ".".join(labels[-3:])
        return ".".join(labels[-2:])
    return host


def region_of_site(url: str) -> str | None:
    """The region a site's address names, when its last label is a country's.

    Args:
        url: An absolute address.

    Returns:
        A numbering-plan region (``FR``); None for a generic domain or an IP address.
    """
    label = (urlsplit(url).hostname or "").rstrip(".").lower().rpartition(".")[2]
    if len(label) != 2 or not label.isalpha():
        return None
    import phonenumbers  # LAZY_ONLY: measured in its guard

    region = _TLD_REGIONS.get(label, label.upper())
    return region if region in phonenumbers.SUPPORTED_REGIONS else None


def region_of_number(e164: str | None) -> str | None:
    """The region a declared phone number belongs to.

    Args:
        e164: A number in E.164, or None.

    Returns:
        Its region; None for no number, or one no plan knows.
    """
    if not e164:
        return None
    import phonenumbers  # LAZY_ONLY: measured in its guard

    try:
        region = phonenumbers.region_code_for_number(phonenumbers.parse(e164, None))
    except phonenumbers.NumberParseException:
        return None
    return str(region) if region else None


@lru_cache(maxsize=1)
def _zone_regions() -> dict[str, str]:
    """The country of every time zone, from the IANA table of one country a zone (read once)."""
    try:
        table = resources.files("tzdata.zoneinfo").joinpath("zone.tab").read_text("utf-8")
    except (ModuleNotFoundError, OSError) as exc:
        logger.warning("browser_zone_table_unreadable", error_type=type(exc).__name__)
        return {}
    rows = (line.split("\t") for line in table.splitlines() if not line.startswith("#"))
    return {columns[2]: columns[0] for columns in rows if len(columns) >= 3}


def region_of_timezone(name: str) -> str | None:
    """The region whose clock a time zone keeps: where its person most likely lives.

    Args:
        name: An IANA zone (``Europe/Paris``).

    Returns:
        Its country; None for a zone that belongs to none (``UTC``) or that the table
        does not hold.
    """
    return _zone_regions().get(name)


def _reaches_a_phone(value: str, regions: tuple[str, ...]) -> bool:
    """Whether a value holds a number some plan knows.

    A region reads the numbers written its national way AND every number written with its
    country's code, so with no region at all only the second kind is read.
    """
    if not any(char.isdigit() for char in value):
        return False
    import phonenumbers  # LAZY_ONLY: measured in its guard

    return any(
        next(iter(phonenumbers.PhoneNumberMatcher(value, region)), None) is not None
        for region in regions or (None,)
    )


def _words(text: str) -> frozenset[str]:
    return frozenset(_WORDS.findall(fold_name(text)))


def carries_contact(values: Iterable[str], owner: Owner, regions: Iterable[str] = ()) -> bool:
    """Whether values hold a way to reach someone, or the person's own whole name.

    Each value is judged alone: the day, month and year of three fields make no phone number.
    The name is the one thing read across them — a form takes it in two fields. The numbering
    plans read ``BROWSER_PHONE_READ_CHARS`` characters of a send and no more: they cost
    milliseconds a thousand (measured), and a form states a number long before that.

    Args:
        values: What a form's fields hold, or what a request sends.
        owner: What the account states of the person.
        regions: More regions a national number may come from (the site's).

    Returns:
        True for an e-mail address, a phone number of a known plan, or every word of a name
        the person gave.
    """
    held = [value for value in values if value]
    if any(_EMAIL.search(value) for value in held):
        return True
    read_in = tuple(dict.fromkeys((*owner.regions, *regions)))
    unread = BROWSER_PHONE_READ_CHARS
    for value in held:
        if unread <= 0:
            break
        if _reaches_a_phone(value[:unread], read_in):
            return True
        unread -= len(value)
    carried = _words(" ".join(held))
    return any(len(name) > 1 and name <= carried for name in map(_words, owner.names))


def declares_identity(input_type: str, autocomplete: str) -> bool:
    """Whether a field declares it takes a way to reach or name a person.

    Args:
        input_type: The field's ``type`` (``text``, ``email``…), any case.
        autocomplete: Its ``autocomplete`` attribute, as written.

    Returns:
        True for an e-mail or phone field, and for the standard's names of a person's
        name, address line, phone, e-mail or account name.
    """
    if input_type.lower() in _IDENTIFYING_TYPES:
        return True
    return any(
        token in _IDENTIFYING_TOKENS or token.startswith(_IDENTIFYING_PREFIXES)
        for token in autocomplete.lower().split()
    )


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char)
        if index % 2:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def is_card_number(value: str) -> bool:
    """Whether a value holds a payment card's number: the person's alone, never typed.

    Sixteen digits, or fifteen under the one network that issues them, with a valid check
    digit. Other numbers carry the same check digit and are none: a company's register
    number takes fourteen digits, a device's identifier fifteen under other prefixes.

    Args:
        value: What would be typed.

    Returns:
        True when it holds one.
    """
    for found in _CARD_CANDIDATE.finditer(value):
        digits = found.group().replace(" ", "").replace("-", "")
        if (len(digits) == 16 or digits.startswith(_FIFTEEN_DIGIT_PREFIXES)) and _luhn(digits):
            return True
    return False


def _leaves(payload: object) -> Iterator[str]:
    """The texts and numbers of a decoded JSON value, in its own order."""
    pending = [payload]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            pending.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            pending.extend(reversed(node))
        elif isinstance(node, str):
            yield node
        elif isinstance(node, int | float) and not isinstance(node, bool):
            yield str(node)


def _multipart_values(content_type: str, body: bytes) -> list[str]:
    """The fields of a multipart form; a file's content is no value the form states."""
    header = b"Content-Type: " + content_type.encode("latin-1", "replace") + b"\r\n\r\n"
    values: list[str] = []
    for part in email.message_from_bytes(header + body).walk():
        content = None if part.is_multipart() else part.get_payload(decode=True)
        if isinstance(content, bytes) and part.get_filename() is None:
            values.append(content.decode("utf-8", "replace"))
    return values


def sent_values(content_type: str, body: bytes) -> list[str]:
    """What a request sends, value by value, whatever its encoding.

    Args:
        content_type: The request's ``Content-Type`` header.
        body: What it sends (read up to ``BROWSER_SENT_BODY_READ_BYTES``).

    Returns:
        A posted form's values; a JSON payload's texts and numbers; any other body whole,
        as sent and with its percent-escapes read.
    """
    kind = content_type.split(";", 1)[0].strip().lower()
    read = body[:BROWSER_SENT_BODY_READ_BYTES]
    if kind == "multipart/form-data":
        return _multipart_values(content_type, read)
    text = read.decode("utf-8", "replace")
    if kind == "application/x-www-form-urlencoded":
        return [value for _name, value in parse_qsl(text)]
    try:
        payload = json.loads(text)
    except ValueError, RecursionError:
        return [text, unquote_plus(text)] if text else []
    return list(_leaves(payload))


def _past(document: str, mark: str, start: int) -> int:
    """Where ``document`` goes on after the next ``mark`` (its end when there is none)."""
    found = document.find(mark, start)
    return len(document) if found < 0 else found + len(mark)


def _past_string(document: str, index: int) -> int:
    """Where ``document`` goes on after the string opened just before ``index``."""
    while index < len(document) and document[index] != '"':
        index += 2 if document[index] == "\\" else 1
    return index + 1


def _tokens(document: str) -> Iterator[str]:
    """A GraphQL document's braces and names, outside every string and comment."""
    index = 0
    while index < len(document):
        char = document[index]
        if char == "#":
            index = _past(document, "\n", index)
        elif document.startswith('"""', index):
            index = _past(document, '"""', index + 3)
        elif char == '"':
            index = _past_string(document, index + 1)
        elif char in "{}":
            yield char
            index += 1
        elif word := _GRAPHQL_NAME.match(document, index):
            yield word.group()
            index = word.end()
        else:
            index += 1


def _operations(document: str) -> list[str]:
    """The kinds of the operations a GraphQL document defines (``query`` for the shorthand).

    Only what stands outside every selection, string and comment is read: a query that
    searches for the word « mutation » is a query.
    """
    kinds: list[str] = []
    depth, named = 0, False
    for token in _tokens(document):
        if token == "{":
            if depth == 0 and not named:
                kinds.append("query")
            depth += 1
        elif token == "}":
            depth -= 1
            named = named and depth > 0
        elif depth == 0:
            if token in _GRAPHQL_OPERATIONS:
                kinds.append(token)
            named = named or token in _GRAPHQL_DEFINITIONS
    return kinds


def declares_a_read(content_type: str, body: bytes) -> bool:
    """Whether a request declares it only reads: a GraphQL document made of queries.

    Args:
        content_type: The request's ``Content-Type`` header.
        body: What it sends.

    Returns:
        True for a JSON body (or a batch of them) whose ``query`` documents define queries
        and nothing else. A persisted query states nothing, so declares nothing.
    """
    if "json" not in content_type.split(";", 1)[0].lower():
        return False
    try:
        payload = json.loads(body[:BROWSER_SENT_BODY_READ_BYTES])
    except ValueError, RecursionError:
        return False
    kinds: list[str] = []
    for request in payload if isinstance(payload, list) else [payload]:
        document = request.get("query") if isinstance(request, dict) else None
        found = _operations(document) if isinstance(document, str) else []
        if not found:
            return False
        kinds.extend(found)
    return bool(kinds) and _GRAPHQL_WRITES.isdisjoint(kinds)


def address_key(url: str) -> str:
    """What an address is recognised by: its host and path, whatever its query.

    An address the person's records gave keeps its authority when a parameter is added or
    dropped; one that names a site's front page is told apart by its query alone.

    Args:
        url: An absolute address.

    Returns:
        The key; empty for an address that is not HTTP(S).
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in ("http", "https") or not host:
        return ""
    path = parts.path.rstrip("/")
    return f"{host}{path}" if path else f"{host}/?{parts.query}"


def _stated(*, contact: bool, account: bool) -> tuple[Stake, ...]:
    """Why an act waits, in the one order every reader states it."""
    stakes: tuple[tuple[Stake, bool], ...] = (("contact", contact), ("account", account))
    return tuple(stake for stake, held in stakes if held)


class ContextStakes:
    """What ONE browser context carries of the person.

    Who they are (their names, where their numbers are read), the sites the context acts on
    under their account, the contacts typed into its pages, and the addresses of the running
    task that came from their own records. The account is kept with the context (its mark):
    the cookies that make it true live there, and a worker that adopts the context reads it.
    """

    def __init__(self) -> None:
        self.owner = Owner()
        self._account: dict[str, None] = {}
        self._everywhere = False
        self._typed: list[tuple[str, str]] = []
        self._private: frozenset[str] = frozenset()
        self._keep: Callable[[str], Awaitable[None]] | None = None

    def serve(self, owner: Owner, private_addresses: Iterable[str] = ()) -> None:
        """A new task: whom it serves, and which of its addresses their own records gave.

        What was typed stays: the page still holds it.

        Args:
            owner: What the account states of the person.
            private_addresses: The keys (:func:`address_key`) of the task's addresses that
                came from the person's own records.
        """
        self.owner = owner
        self._private = frozenset(key for key in private_addresses if key)

    def kept_by(self, keep: Callable[[str], Awaitable[None]]) -> None:
        """Say how the account's mark is written on the context each time it grows."""
        self._keep = keep

    @property
    def mark(self) -> str:
        """The account as the context keeps it: its sites, or « every site » past the bound."""
        sites = "|".join(self._account)
        overflows = self._everywhere or len(sites) > BROWSER_ACCOUNT_MARK_MAX_CHARS
        return BROWSER_ACCOUNT_MARK_EVERYWHERE if overflows else sites

    def restore(self, mark: str | None) -> None:
        """Take up the account a context was marked with (another worker held it).

        Args:
            mark: What :attr:`mark` gave; None or empty for a context with no account.
        """
        if mark == BROWSER_ACCOUNT_MARK_EVERYWHERE:
            self._everywhere = True
            return
        self._account.update(dict.fromkeys(site for site in (mark or "").split("|") if site))

    async def grant_account(self, url: str) -> None:
        """The context now acts under the person's account on ``url``'s site.

        Args:
            url: An address of the site they signed in on, were sent to, or gave a contact to.
        """
        site = site_of(url)
        if not site or site in self._account:
            return
        self._account[site] = None
        if self._keep is not None:
            await self._keep(self.mark)

    def under_account(self, url: str) -> bool:
        """Whether a request to ``url`` acts under the person's account."""
        site = site_of(url)
        return bool(site) and (self._everywhere or site in self._account)

    def is_private(self, url: str) -> bool:
        """Whether the task was given ``url`` from one of the person's own records."""
        return address_key(url) in self._private

    def typed(self, name: str, value: str, *, identifying: bool, page_url: str) -> None:
        """Remember a value typed into a page when it reaches or names someone.

        A script may send it without any form: it is then found in what the script sends.

        Args:
            name: How the field is named on the page.
            value: What was typed.
            identifying: Whether the field declares it takes a way to reach or name a person.
            page_url: The page's address.
        """
        text = value.strip()
        pair = (name, text)
        if len(text) < BROWSER_TYPED_CONTACT_MIN_CHARS or pair in self._typed:
            return
        if identifying or carries_contact([text], self.owner, self._regions(page_url)):
            self._typed.append(pair)
            del self._typed[:-BROWSER_TYPED_CONTACTS_KEPT]

    def of_form(self, facts: Mapping[str, Any], page_url: str) -> tuple[Stake, ...]:
        """What sending a form would carry of the person, read before the act.

        Args:
            facts: What the page said of the form: ``method``, ``action``, ``valid``,
                ``secret`` (a filled secret field) and its filled ``fields`` as
                ``(name, value, type, autocomplete)``.
            page_url: The page's address.

        Returns:
            Why the act waits for the person; empty when it carries nothing of them, or
            when the browser would not send the form at all.
        """
        if not facts.get("valid", True):
            return ()
        fields = [tuple(map(str, field)) for field in facts.get("fields") or []]
        action = str(facts.get("action") or page_url)
        declared = any(declares_identity(kind, tokens) for _name, _value, kind, tokens in fields)
        values = (value for _name, value, _kind, _tokens in fields)
        regions = self._regions(page_url, action)
        writes = not reads_by_contract(str(facts.get("method") or "get"))
        return _stated(
            contact=declared or carries_contact(values, self.owner, regions),
            account=bool(facts.get("secret")) or (writes and self._under(action, page_url)),
        )

    def of_send(
        self,
        *,
        method: str,
        url: str,
        resource_type: str,
        content_type: str,
        body: bytes,
        page_url: str,
    ) -> tuple[tuple[Stake, ...], tuple[tuple[str, str], ...]]:
        """What a request carries of the person, judged as it leaves.

        A document is a form the page posts: its values are read as a form's. A script's
        payload names images and versions in an address's shape, so only what was TYPED is
        looked for in it. Under account a script's send asks unless it declares a read or
        awaits no answer; what goes to another site is not the account's.

        Args:
            method: The request's method.
            url: Where it goes.
            resource_type: ``document`` for a navigation; ``fetch``, ``xhr`` or ``ping``.
            content_type: Its ``Content-Type`` header.
            body: What it sends.
            page_url: The address of the page it leaves.

        Returns:
            Why it waits for the person, and the typed contacts it carries (name, value).
        """
        if reads_by_contract(method):
            return (), ()
        document = resource_type == "document"
        if not (document or self._typed or self.under_account(url)):
            return (), ()  # a script's send that could carry nothing: its payload is not read
        leaves = sent_values(content_type, body)
        carried = tuple(pair for pair in self._typed if any(pair[1] in leaf for leaf in leaves))
        if document:
            regions = self._regions(page_url, url)
            contact = bool(carried) or carries_contact(leaves, self.owner, regions)
            account = self._under(url, page_url)
        else:
            contact = bool(carried)
            account = (
                resource_type != _ANSWERLESS
                and self.under_account(url)
                and not declares_a_read(content_type, body)
            )
        return _stated(contact=contact, account=account), carried

    def _under(self, *urls: str) -> bool:
        """Whether one of ``urls`` is of a site the context acts on under the person's account."""
        return any(self.under_account(url) for url in urls)

    @staticmethod
    def _regions(*urls: str) -> tuple[str, ...]:
        """The regions the sites of ``urls`` name: a shop's own numbers are read there."""
        return tuple(region for region in map(region_of_site, urls) if region)


__all__ = [
    "SAFE_METHODS",
    "ContextStakes",
    "Owner",
    "Stake",
    "address_key",
    "carries_contact",
    "declares_a_read",
    "declares_identity",
    "is_card_number",
    "reads_by_contract",
    "region_of_number",
    "region_of_site",
    "region_of_timezone",
    "sent_values",
    "site_of",
]

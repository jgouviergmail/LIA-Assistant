"""Who wrote an e-mail that arrived in LIA's own mailbox (spec 2026-12-23, §4).

The person's e-mail runs a turn as their own words, so « the person wrote it » is PROVED
or it is not said: anything else is set aside and no model reads it. Pure functions of a
message's headers, in the order the provider hands them (the raw message's, measured).

The proof, each step refusing on doubt:

1. **One sender, read plainly.** Exactly one ``From`` header, in the plain form a mail
   client writes — the address alone, or a display name then ``<address>`` — naming the
   account's verified address. The grammar is this module's own: what a general parser
   makes of an odd line (a group, a route, two addresses, a comment) differs from one
   parser to the next, and a line that needs interpreting is nobody's. Two addresses
   are one mailbox by ``mailbox_identity`` alone, and every name, token and domain read
   here loses the case of its ASCII letters ONLY: a look-alike letter is never the
   letter it resembles (« ß » is not « ss », a long « s » spells no ``pass``).
2. **Google's verdict, read where only Google writes.** A receiving server adds its
   headers ABOVE everything the sender wrote, and Google's block was measured on real
   messages: ``Delivered-To``, ``Received``, a few of its own trace headers, its ARC set,
   then ``Return-Path``, ``Received``, ``Received-SPF`` and its ``Authentication-Results``
   last. The grammar below is positional: a verdict a sender planted sits under the block
   and is never read, and a block that merely contains the right names — a forged one
   under a line another delivery added — is refused.
3. **Two stamps that agree.** The ``ARC-Authentication-Results`` and the
   ``Authentication-Results`` of that block both say ``dmarc=pass`` for the domain of the
   ``From`` address. Where the domain publishes no policy, a DKIM signature of exactly
   that domain stands in; SPF alone never does. A stamp is read clause by clause, the
   method being a clause's FIRST word: an envelope sender may hold « = », and a quoted one
   « ; » and a whole forged clause — a stamp holding a quote, a backslash or an unbalanced
   comment is not read at all. Two quoted values are the provider's own way of writing a
   bare word and are read (measured on 300 real messages): the first characters of a DKIM
   signature that hold a « / », and an envelope sender whose local part holds a « = » —
   each a whole word with no blank, « ; », parenthesis or quote in it, so nothing a sender
   chose can ride in them.
4. **Not automatic.** The person's vacation responder answers from their own address: an
   automatic message is theirs and still runs no turn.

What this proves is the sender's DOMAIN; that the exact address is the person's is their
provider's doing (Gmail verifies a sending identity before allowing it).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.infrastructure.email.mailbox_identity import (
    PLAIN_ADDRESS,
    canonical_domain,
    fold_ascii_case,
    same_mailbox,
)

__all__ = ["UNPROVEN_REASONS", "AuthorReason", "AuthorVerdict", "Authorship", "judge_author"]


class AuthorVerdict(StrEnum):
    """Whose message it is."""

    #: The person wrote it, proved: it may run a turn.
    PERSON = "person"
    #: Another sender's.
    OTHER_SENDER = "other_sender"
    #: It names the person's address and the proof fails.
    UNPROVEN = "unproven"
    #: The person's own address, proved — and written by no person.
    AUTOMATIC = "automatic"


class AuthorReason(StrEnum):
    """Why a message is not the person's to answer: a code, kept with its row."""

    NOT_OWNER_ADDRESS = "not_owner_address"
    SEVERAL_FROM = "several_from"
    NO_GOOGLE_BLOCK = "no_google_block"
    UNKNOWN_BLOCK_HEADER = "unknown_block_header"
    UNREADABLE_STAMP = "unreadable_stamp"
    STAMPS_DISAGREE = "stamps_disagree"
    DMARC_NOT_PASS = "dmarc_not_pass"
    DOMAIN_MISMATCH = "domain_mismatch"
    AUTO_SUBMITTED = "auto_submitted"
    BULK = "bulk"
    LIST = "list"
    EMPTY_RETURN_PATH = "empty_return_path"


#: The reasons of an :attr:`AuthorVerdict.UNPROVEN` verdict: what the card counts apart.
UNPROVEN_REASONS: Final[frozenset[AuthorReason]] = frozenset(
    {
        AuthorReason.SEVERAL_FROM,
        AuthorReason.NO_GOOGLE_BLOCK,
        AuthorReason.UNKNOWN_BLOCK_HEADER,
        AuthorReason.UNREADABLE_STAMP,
        AuthorReason.STAMPS_DISAGREE,
        AuthorReason.DMARC_NOT_PASS,
        AuthorReason.DOMAIN_MISMATCH,
    }
)


@dataclass(frozen=True, slots=True)
class Authorship:
    """Whose message it is, and why it is not the person's when it is not.

    Attributes:
        verdict: Whose it is.
        reason: Why it runs no turn; None for the person's own.
    """

    verdict: AuthorVerdict
    reason: AuthorReason | None = None


_Header = tuple[str, str]

_NOT_THEIRS: Final = Authorship(AuthorVerdict.OTHER_SENDER, AuthorReason.NOT_OWNER_ADDRESS)

# --- 1. the sender ------------------------------------------------------------------

#: A ``From`` value longer than this is no sender line a client writes: it is not read.
_FROM_MAX_CHARS: Final = 1000
#: An address with nothing to interpret (the one grammar, ``mailbox_identity``).
_ADDRESS: Final = PLAIN_ADDRESS
_PLAIN_ADDRESS: Final = re.compile(_ADDRESS)
#: A display name, then the address between brackets, then nothing. Outside its quoted
#: strings a display name holds none of the characters that open another reading of the
#: line: a second address, a group, a route, a comment.
_NAMED_ADDRESS: Final = re.compile(rf"[^<>()\[\]\\,;:@]*<({_ADDRESS})>")


def _outside_quotes(value: str) -> str:
    """``value`` without its quoted strings.

    A quoted display name may hold any character, a whole address included: nothing
    inside it is read.
    """
    kept: list[str] = []
    quoted = escaped = False
    for char in value:
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif not quoted:
            kept.append(char)
    return "".join(kept)


def _plain_sender(value: str) -> str | None:
    """The address of a sender line written plainly, the only form read as a sender.

    The grammar is this module's own, on purpose: what a general parser makes of an
    odd line differs from one parser to the next, and the address read here is whose
    turn runs. A line is the address alone, or a display name — words, or a quoted
    string — followed by ``<address>`` and nothing after.

    Args:
        value: The header value, on one line.

    Returns:
        The address, or None for any other form: several addresses, a group, a route,
        a comment, a quote inside the brackets or left open before them.
    """
    if _PLAIN_ADDRESS.fullmatch(value):
        return value
    named = _NAMED_ADDRESS.fullmatch(_outside_quotes(value))
    if named is None:
        return None
    # Read outside the quotes, it must ALSO be how the line ends as written: a quote
    # inside the brackets, or one left open before them, changes which address it is.
    address = named.group(1)
    return address if value.endswith(f"<{address}>") else None


def _sender(named: Sequence[_Header], owner_address: str) -> str | Authorship:
    """The domain the person's address is written under, or why the message is not theirs.

    Args:
        named: The headers, their names in lower case.
        owner_address: The account's verified address.

    Returns:
        The domain of the address the ``From`` header names — the person's, as that line
        writes it (Gmail's two domains are one mailbox and two domains), in its ASCII
        form — or the verdict: another sender's when no ``From`` line holds the person's
        address anywhere, unproven when one does and the message has not one plain
        sender line naming it.
    """
    values = [" ".join(value.split()) for name, value in named if name == "from"]
    mentioned = (
        address
        for value in values
        if len(value) <= _FROM_MAX_CHARS
        for address in _PLAIN_ADDRESS.findall(value)
    )
    if not any(same_mailbox(address, owner_address) for address in mentioned):
        return _NOT_THEIRS
    single = _plain_sender(values[0]) if len(values) == 1 else None
    domain = canonical_domain(single.rpartition("@")[2]) if single is not None else None
    if domain is None or not same_mailbox(single, owner_address):
        return Authorship(AuthorVerdict.UNPROVEN, AuthorReason.SEVERAL_FROM)
    return domain


# --- 2. the block only Google writes -------------------------------------------------

_GOOGLE: Final = "mx.google.com"
_VERDICT: Final = "authentication-results"
#: The block, top to bottom (measured): two lines, Google's own trace decorations, then
#: the six lines its receiving server writes in one go above its verdict.
_BLOCK_HEAD: Final = ("delivered-to", "received")
_BLOCK_DECORATIONS: Final = frozenset(
    {"x-forwarded-encrypted", "x-google-smtp-source", "x-received"}
)
_BLOCK_TAIL: Final = (
    "arc-seal",
    "arc-message-signature",
    "arc-authentication-results",
    "return-path",
    "received",
    "received-spf",
)
_BLOCK_VOCABULARY: Final = frozenset({*_BLOCK_HEAD, *_BLOCK_DECORATIONS, *_BLOCK_TAIL})


@dataclass(frozen=True, slots=True)
class _Block:
    """What Google's block states: its two stamps and the envelope sender it recorded."""

    arc_stamp: str
    stamp: str
    return_path: str


def _google_block(named: Sequence[_Header]) -> _Block | AuthorReason:
    """Read the block Google wrote above the message, or say why there is none to trust.

    Args:
        named: The headers, names case-folded, in the message's order.

    Returns:
        The block's two stamps and its ``Return-Path``; else the reason: a header
        Google never writes there, or names that do not stand in the measured order.
    """
    names = [name for name, _ in named]
    if _VERDICT not in names:
        return AuthorReason.NO_GOOGLE_BLOCK
    end = names.index(_VERDICT)
    above = names[:end]
    if any(name not in _BLOCK_VOCABULARY for name in above):
        return AuthorReason.UNKNOWN_BLOCK_HEADER
    head, tail = len(_BLOCK_HEAD), len(_BLOCK_TAIL)
    shaped = (
        tuple(above[:head]) == _BLOCK_HEAD
        and tuple(above[-tail:]) == _BLOCK_TAIL
        and all(name in _BLOCK_DECORATIONS for name in above[head:-tail])
    )
    if not shaped:
        return AuthorReason.NO_GOOGLE_BLOCK
    return _Block(arc_stamp=named[end - 4][1], stamp=named[end][1], return_path=named[end - 3][1])


# --- 3. the two stamps ----------------------------------------------------------------

_DMARC_PASS: Final = "pass"
#: « No policy published »: the same as a stamp that carries no DMARC verdict.
_DMARC_NONE: Final = "none"


@dataclass(frozen=True, slots=True)
class _Stamp:
    """What one of Google's stamps says.

    Attributes:
        dmarc: The DMARC result; None when the domain publishes no policy.
        judged_domain: The domain DMARC judged (``header.from``), in its ASCII form;
            None when the verdict names none that reads.
        signed_by: The domains whose DKIM signature passed, in their ASCII form.
    """

    dmarc: str | None
    judged_domain: str | None
    signed_by: frozenset[str]


#: The two values the provider writes between quotes although nothing in them needs
#: interpreting — a bare word may hold neither a « / » nor a « = » — measured on 300
#: messages of a real mailbox (2026-12-24), where no other property was ever quoted:
#:
#: - the first characters of a DKIM signature when one of them is a « / », about one
#:   signature in eight (it had the person's own e-mail refused): the base64 alphabet;
#: - the envelope sender when its local part holds a « = » — the address a sending service
#:   bounces to, a forwarder's or a provider's rewriting — 14 messages in 300 (someone whose
#:   provider writes their envelope so was never answered): an address in its plain form.
#:
#: Each is a whole word of its clause and holds no blank, no « ; », no parenthesis, no quote
#: and no backslash: read out of its quotes it can neither add a clause nor hide one. Any
#: other quote leaves the stamp unread.
_QUOTED_AS_A_BARE_WORD: Final = re.compile(
    r"(?<![^\s;])(?:"
    r'header\.b="[A-Za-z0-9+/]{1,64}"'
    r"|"
    r'smtp\.mailfrom="[A-Za-z0-9!#$%&\'*+/=?^_`{|}~.-]{1,255}@[A-Za-z0-9.-]{1,255}"'
    r")(?![^\s;])",
    re.ASCII | re.IGNORECASE,
)


def _without_its_quotes(quoted: re.Match[str]) -> str:
    """A value the provider quoted as a bare word, as that word."""
    return quoted.group(0).replace('"', "")


def _clauses(value: str) -> list[list[str]] | None:
    """A results header's « ; »-separated clauses, each as its words, comments dropped.

    Args:
        value: The header value.

    Returns:
        The clauses; None when the value cannot be read as written — it holds a quote
        other than those of the two values the provider quotes as bare words, or a
        backslash (a quoted string may hide a « ; »), or its comments do not close.
    """
    value = _QUOTED_AS_A_BARE_WORD.sub(_without_its_quotes, value)
    if '"' in value or "\\" in value:
        return None
    depth = 0
    kept: list[str] = []
    for char in value:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return None
            kept.append(" ")
        elif not depth:
            kept.append(char)
    if depth:
        return None
    return [clause.split() for clause in "".join(kept).split(";")]


def _property(words: Sequence[str], name: str) -> list[str]:
    """The values a clause gives a property (``header.from=…``), as written."""
    prefix = f"{name}="
    return [word[len(prefix) :] for word in words if fold_ascii_case(word).startswith(prefix)]


#: One result clause: its method, its result, its other words.
_Result = tuple[str, str, Sequence[str]]


def _results(clauses: Sequence[Sequence[str]]) -> list[_Result] | None:
    """Each result clause as (method, result, its other words); None when one is no result."""
    results: list[_Result] = []
    for words in clauses:
        if not words or words == [_DMARC_NONE]:
            continue
        method, equals, result = fold_ascii_case(words[0]).partition("=")
        if not equals or not method or not result:
            return None
        results.append((method, result, words[1:]))
    return results


def _stamp_results(value: str, *, arc: bool) -> list[_Result] | AuthorReason:
    """The result clauses of one of the block's stamps, when it is Google's and reads.

    Args:
        value: The header value.
        arc: Whether it is the ``ARC-Authentication-Results`` (an instance, then the
            service), the ``Authentication-Results`` (the service alone) otherwise.

    Returns:
        The clauses after the service's name; else the reason: another service's
        stamp, or one that cannot be read as written.
    """
    clauses = _clauses(value)
    if clauses is None:
        return AuthorReason.UNREADABLE_STAMP
    lead = 2 if arc else 1
    if clauses[lead - 1 : lead] != [[_GOOGLE]]:
        return AuthorReason.NO_GOOGLE_BLOCK
    results = _results(clauses[lead:])
    return AuthorReason.UNREADABLE_STAMP if results is None else results


def _signed_by(results: Sequence[_Result]) -> frozenset[str]:
    """The domains whose DKIM signature passed, as the signing address or domain says."""
    signing = (
        canonical_domain(named.rpartition("@")[2])
        for method, result, words in results
        if method == "dkim" and result == _DMARC_PASS
        for named in (*_property(words, "header.i"), *_property(words, "header.d"))
    )
    return frozenset(domain for domain in signing if domain is not None)


def _read_stamp(value: str, *, arc: bool) -> _Stamp | AuthorReason:
    """Read one of the block's two stamps.

    Args:
        value: The header value.
        arc: Whether it is the ``ARC-Authentication-Results``.

    Returns:
        What the stamp says; else the reason: another service's, or one that cannot be
        read as written (two DMARC verdicts, a verdict that names two domains).
    """
    results = _stamp_results(value, arc=arc)
    if isinstance(results, AuthorReason):
        return results
    verdicts = [
        (result, _property(words, "header.from"))
        for method, result, words in results
        if method == "dmarc"
    ]
    if len(verdicts) > 1 or any(len(judged) > 1 for _, judged in verdicts):
        return AuthorReason.UNREADABLE_STAMP
    signed_by = _signed_by(results)
    if not verdicts or verdicts[0][0] == _DMARC_NONE:
        return _Stamp(dmarc=None, judged_domain=None, signed_by=signed_by)
    result, judged = verdicts[0]
    return _Stamp(
        dmarc=result,
        judged_domain=canonical_domain(judged[0]) if judged else None,
        signed_by=signed_by,
    )


def _unproved(block: _Block, domain: str) -> AuthorReason | None:
    """Why the block's two stamps do not prove ``domain`` sent the message; None when they do.

    Args:
        block: Google's block.
        domain: The domain of the ``From`` address, in its ASCII form.

    Returns:
        The reason, or None: both stamps say ``dmarc=pass`` for that domain — or, the
        domain publishing no policy, both hold a DKIM signature of exactly that domain.
    """
    arc = _read_stamp(block.arc_stamp, arc=True)
    if isinstance(arc, AuthorReason):
        return arc
    final = _read_stamp(block.stamp, arc=False)
    if isinstance(final, AuthorReason):
        return final
    if arc.dmarc != final.dmarc:
        return AuthorReason.STAMPS_DISAGREE
    if final.dmarc is None:
        signed = domain in arc.signed_by and domain in final.signed_by
        return None if signed else AuthorReason.DMARC_NOT_PASS
    if final.dmarc != _DMARC_PASS:
        return AuthorReason.DMARC_NOT_PASS
    if arc.judged_domain != domain or final.judged_domain != domain:
        return AuthorReason.DOMAIN_MISMATCH
    return None


# --- 4. automatic messages -------------------------------------------------------------

_BULK_PRECEDENCES: Final = frozenset({"bulk", "junk", "list"})
#: The ``Return-Path`` of a message nobody is to answer (a bounce, a responder).
_NO_ENVELOPE_SENDER: Final = frozenset({"", "<>"})
#: The marks, in the order they are told when a message carries several.
_AUTOMATIC_ORDER: Final = (AuthorReason.AUTO_SUBMITTED, AuthorReason.BULK, AuthorReason.LIST)


def _automatic_mark(name: str, value: str) -> AuthorReason | None:
    """The automatic mark one header is, if it is one."""
    if name == "auto-submitted":
        said = fold_ascii_case(value.partition(";")[0].strip())
        return None if said == "no" else AuthorReason.AUTO_SUBMITTED
    if name == "precedence":
        return AuthorReason.BULK if fold_ascii_case(value.strip()) in _BULK_PRECEDENCES else None
    return AuthorReason.LIST if name.startswith("list-") else None


def _automatic(named: Sequence[_Header], return_path: str) -> AuthorReason | None:
    """Why the message was written by no person; None when nothing says so.

    Args:
        named: The headers, names case-folded.
        return_path: The envelope sender Google recorded.

    Returns:
        The first mark found: an empty envelope sender, ``Auto-Submitted`` other than
        ``no``, a bulk ``Precedence``, a list header.
    """
    if return_path.strip() in _NO_ENVELOPE_SENDER:
        return AuthorReason.EMPTY_RETURN_PATH
    marks = {_automatic_mark(name, value) for name, value in named}
    return next((mark for mark in _AUTOMATIC_ORDER if mark in marks), None)


def judge_author(headers: Sequence[tuple[str, str]], *, owner_address: str) -> Authorship:
    """Say whose message this is, from its headers alone.

    Args:
        headers: The message's headers as (name, value), in the raw message's order.
        owner_address: The account's verified address.

    Returns:
        The person's (``reason`` None) only when every step of the proof holds; else
        another sender's, unproven or automatic, with its reason.
    """
    named = [(fold_ascii_case(name), value) for name, value in headers]
    domain = _sender(named, owner_address)
    if isinstance(domain, Authorship):
        return domain
    block = _google_block(named)
    if not isinstance(block, _Block):
        return Authorship(AuthorVerdict.UNPROVEN, block)
    unproved = _unproved(block, domain)
    if unproved is not None:
        return Authorship(AuthorVerdict.UNPROVEN, unproved)
    automatic = _automatic(named, block.return_path)
    if automatic is not None:
        return Authorship(AuthorVerdict.AUTOMATIC, automatic)
    return Authorship(AuthorVerdict.PERSON)
